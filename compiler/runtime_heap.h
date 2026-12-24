/* Garbage-collected heap for LIG values.
 *
 * Collection is conservative: any aligned word on the machine stack, in a
 * saved register, in a global slot or in a live SCANNED cell that points into
 * a cell keeps that cell alive. Cells never move, so generated code and C
 * helpers can hold plain pointers without registering them.
 *
 * Cells up to SMALL_LIMIT bytes share pages of equal-sized cells; larger ones
 * are allocated separately. Buffers holding no LIG values use plain malloc. */

#ifndef LIG_GC_INTERVAL
#define LIG_GC_INTERVAL ((size_t)32 << 20)
#endif

typedef enum { SCANNED, UNSCANNED } CellKind;
enum { CELL_FREE, CELL_USED, CELL_MARKED };
enum { CELL_ALIGN = 16, HEAP_PAGE = 1 << 16, REGION_PAGES = 16, SMALL_LIMIT = 8192, CLASS_LIMIT = 80 };

typedef struct FreeCell { struct FreeCell *next; } FreeCell;

typedef struct Page {
    struct Page *next;
    uint32_t cell_size; /* zero while the page is unused */
    uint32_t cell_count;
    uint32_t first; /* offset of the first cell */
    uint8_t kind;
    uint8_t size_class;
    uint8_t states[];
} Page;

typedef struct {
    size_t index; /* position in heap.large */
    size_t size;
    uint8_t kind;
    uint8_t marked;
} LargeCell;

_Static_assert(sizeof(LargeCell) % 8 == 0 && sizeof(uintptr_t) == 8, "heap layout");
enum { LARGE_HEADER = (sizeof(LargeCell) + CELL_ALIGN - 1) / CELL_ALIGN * CELL_ALIGN };

typedef struct { uintptr_t start, end; } Span;

static struct {
    FreeCell *available[2][CLASS_LIMIT];
    uint32_t class_size[CLASS_LIMIT];
    uint8_t class_of[SMALL_LIMIT / CELL_ALIGN + 1];
    Page *unused;
    uintptr_t *regions; /* sorted page-aligned addresses */
    size_t region_count, region_capacity;
    LargeCell **large;
    size_t large_count, large_capacity;
    Span *pending; /* marked cells whose contents are not scanned yet */
    size_t pending_count, pending_capacity;
    size_t allocated; /* bytes since the last collection */
    size_t threshold;
    uintptr_t stack_base;
} heap;

/* Values reachable from the runtime itself. */
static Object *objects; /* instances with a destructor, newest first */
static SpecialValue *special_values;
extern uint64_t lig_native_globals[], lig_native_globals_end[];

static void *plain_resize(void *memory, size_t bytes) {
    void *grown = realloc(memory, bytes);
    if (!grown)
        fail("memory allocation failed");
    return grown;
}

static void heap_start(void *stack_base) {
    heap.stack_base = (uintptr_t)stack_base;
    heap.threshold = LIG_GC_INTERVAL;
    size_t class = 0, size = 0;
    for (size_t units = 0; units <= SMALL_LIMIT / CELL_ALIGN; ++units) {
        if (units * CELL_ALIGN > size) {
            /* Exact sizes up to 512 bytes, then steps of about one eighth. */
            size_t step = size < 512 ? CELL_ALIGN : size / 8 / CELL_ALIGN * CELL_ALIGN;
            size = size + step < SMALL_LIMIT ? size + step : SMALL_LIMIT;
            heap.class_size[++class] = (uint32_t)size;
        }
        heap.class_of[units] = (uint8_t)class;
    }
}

static Page *page_of(uintptr_t address) {
    size_t low = 0, high = heap.region_count;
    while (low < high) {
        size_t middle = low + (high - low) / 2;
        if (address < heap.regions[middle])
            high = middle;
        else if (address - heap.regions[middle] >= (uintptr_t)REGION_PAGES * HEAP_PAGE)
            low = middle + 1;
        else
            return (Page *)(address & ~(uintptr_t)(HEAP_PAGE - 1));
    }
    return NULL;
}

static void add_region(void) {
    unsigned char *memory = malloc((size_t)(REGION_PAGES + 1) * HEAP_PAGE);
    if (!memory)
        fail("memory allocation failed");
    uintptr_t start = ((uintptr_t)memory + HEAP_PAGE - 1) & ~(uintptr_t)(HEAP_PAGE - 1);
    if (heap.region_count == heap.region_capacity) {
        heap.region_capacity = heap.region_capacity ? heap.region_capacity * 2 : 64;
        heap.regions = plain_resize(heap.regions, heap.region_capacity * sizeof(*heap.regions));
    }
    size_t slot = heap.region_count++;
    for (; slot && heap.regions[slot - 1] > start; --slot)
        heap.regions[slot] = heap.regions[slot - 1];
    heap.regions[slot] = start;
    for (int i = REGION_PAGES - 1; i >= 0; --i) {
        Page *page = (Page *)(start + (uintptr_t)i * HEAP_PAGE);
        page->cell_size = 0;
        page->next = heap.unused;
        heap.unused = page;
    }
}

static void *cell_at(Page *page, size_t index) {
    return (unsigned char *)page + page->first + index * page->cell_size;
}

static void make_available(Page *page, size_t index) {
    FreeCell *cell = cell_at(page, index);
    cell->next = heap.available[page->kind][page->size_class];
    heap.available[page->kind][page->size_class] = cell;
}

static void add_page(CellKind kind, size_t class) {
    if (!heap.unused)
        add_region();
    Page *page = heap.unused;
    heap.unused = page->next;
    uint32_t size = heap.class_size[class];
    uint32_t count = (HEAP_PAGE - sizeof(Page) - CELL_ALIGN) / (size + 1);
    *page = (Page){NULL, size, count, (uint32_t)((sizeof(Page) + count + CELL_ALIGN - 1) / CELL_ALIGN * CELL_ALIGN),
                   (uint8_t)kind, (uint8_t)class};
    memset(page->states, CELL_FREE, count);
    for (size_t i = count; i != 0; --i)
        make_available(page, i - 1);
}

static void push_pending(uintptr_t start, size_t size) {
    if (heap.pending_count == heap.pending_capacity) {
        heap.pending_capacity = heap.pending_capacity ? heap.pending_capacity * 2 : 1024;
        heap.pending = plain_resize(heap.pending, heap.pending_capacity * sizeof(*heap.pending));
    }
    heap.pending[heap.pending_count++] = (Span){start, start + size};
}

static void mark_address(uintptr_t address) {
    Page *page = page_of(address);
    if (page) {
        uintptr_t offset = address - (uintptr_t)page;
        if (!page->cell_size || offset < page->first)
            return;
        size_t index = (offset - page->first) / page->cell_size;
        if (index >= page->cell_count || page->states[index] != CELL_USED)
            return;
        page->states[index] = CELL_MARKED;
        if (page->kind == SCANNED)
            push_pending((uintptr_t)cell_at(page, index), page->cell_size);
        return;
    }
    size_t low = 0, high = heap.large_count;
    while (low < high) {
        size_t middle = low + (high - low) / 2;
        LargeCell *cell = heap.large[middle];
        uintptr_t start = (uintptr_t)cell + LARGE_HEADER;
        if (address < start)
            high = middle;
        else if (address - start >= cell->size)
            low = middle + 1;
        else {
            if (!cell->marked) {
                cell->marked = 1;
                if (cell->kind == SCANNED)
                    push_pending(start, cell->size);
            }
            return;
        }
    }
}

static void mark_span(uintptr_t start, uintptr_t end) {
    for (; start + sizeof(uintptr_t) <= end; start += sizeof(uintptr_t))
        mark_address(*(const uintptr_t *)start);
}

static int compare_large(const void *left, const void *right) {
    uintptr_t a = (uintptr_t)*(LargeCell *const *)left, b = (uintptr_t)*(LargeCell *const *)right;
    return (a > b) - (a < b);
}

static size_t sweep(void) {
    size_t live = 0, kept = 0;
    memset(heap.available, 0, sizeof(heap.available));
    for (size_t region = 0; region < heap.region_count; ++region)
        for (size_t i = 0; i < REGION_PAGES; ++i) {
            Page *page = (Page *)(heap.regions[region] + i * HEAP_PAGE);
            if (!page->cell_size)
                continue;
            size_t used = 0;
            for (size_t cell = 0; cell < page->cell_count; ++cell)
                used += page->states[cell] == CELL_MARKED;
            if (!used) {
                page->cell_size = 0;
                page->next = heap.unused;
                heap.unused = page;
                continue;
            }
            live += used * page->cell_size;
            for (size_t cell = page->cell_count; cell-- != 0;) {
                if (page->states[cell] == CELL_MARKED)
                    page->states[cell] = CELL_USED;
                else {
                    page->states[cell] = CELL_FREE;
                    make_available(page, cell);
                }
            }
        }
    for (size_t i = 0; i < heap.large_count; ++i) {
        LargeCell *cell = heap.large[i];
        if (!cell->marked) {
            free(cell);
            continue;
        }
        cell->marked = 0;
        cell->index = kept;
        heap.large[kept++] = cell;
        live += cell->size;
    }
    heap.large_count = kept;
    return live;
}

static __attribute__((noinline)) void collect(void) {
    /* Callers may keep their only reference in a callee-saved register. */
    uintptr_t registers[28];
#ifdef _WIN32
    __asm__ volatile(
        "movq %%rbx, 0(%0)\n movq %%rbp, 8(%0)\n movq %%r12, 16(%0)\n movq %%r13, 24(%0)\n"
        "movq %%r14, 32(%0)\n movq %%r15, 40(%0)\n movq %%rsi, 48(%0)\n movq %%rdi, 56(%0)\n"
        "movups %%xmm6, 64(%0)\n movups %%xmm7, 80(%0)\n movups %%xmm8, 96(%0)\n movups %%xmm9, 112(%0)\n"
        "movups %%xmm10, 128(%0)\n movups %%xmm11, 144(%0)\n movups %%xmm12, 160(%0)\n movups %%xmm13, 176(%0)\n"
        "movups %%xmm14, 192(%0)\n movups %%xmm15, 208(%0)\n" : : "a"(registers) : "memory");
#else
    memset(registers, 0, sizeof(registers));
    __asm__ volatile(
        "movq %%rbx, 0(%0)\n movq %%rbp, 8(%0)\n movq %%r12, 16(%0)\n movq %%r13, 24(%0)\n"
        "movq %%r14, 32(%0)\n movq %%r15, 40(%0)\n" : : "a"(registers) : "memory");
#endif
    if (heap.large_count)
        qsort(heap.large, heap.large_count, sizeof(*heap.large), compare_large);
    mark_span((uintptr_t)registers, (uintptr_t)(registers + 28));
    mark_span((uintptr_t)__builtin_frame_address(0) & ~(uintptr_t)7, heap.stack_base);
    mark_span((uintptr_t)lig_native_globals, (uintptr_t)lig_native_globals_end);
    mark_address((uintptr_t)objects);
    mark_address((uintptr_t)special_values);
    while (heap.pending_count) {
        Span span = heap.pending[--heap.pending_count];
        mark_span(span.start, span.end);
    }
    size_t live = sweep();
    heap.allocated = 0;
    heap.threshold = live > LIG_GC_INTERVAL ? live : LIG_GC_INTERVAL;
}

static void *new_cell(size_t count, size_t unit, size_t overhead, CellKind kind) {
    if (count > (SIZE_MAX - overhead - LARGE_HEADER - CELL_ALIGN) / unit)
        fail("memory allocation failed");
    /* One spare byte keeps a pointer just past the contents inside the cell. */
    size_t size = overhead + count * unit + 1;
    if (heap.allocated >= heap.threshold)
        collect();
    void *memory;
    if (size <= SMALL_LIMIT) {
        size_t class = heap.class_of[(size + CELL_ALIGN - 1) / CELL_ALIGN];
        if (!heap.available[kind][class])
            add_page(kind, class);
        FreeCell *cell = heap.available[kind][class];
        heap.available[kind][class] = cell->next;
        Page *page = (Page *)((uintptr_t)cell & ~(uintptr_t)(HEAP_PAGE - 1));
        page->states[((uintptr_t)cell - (uintptr_t)page - page->first) / page->cell_size] = CELL_USED;
        size = page->cell_size;
        memory = cell;
    } else {
        LargeCell *cell = malloc(LARGE_HEADER + size);
        if (!cell)
            fail("memory allocation failed");
        if (heap.large_count == heap.large_capacity) {
            heap.large_capacity = heap.large_capacity ? heap.large_capacity * 2 : 64;
            heap.large = plain_resize(heap.large, heap.large_capacity * sizeof(*heap.large));
        }
        *cell = (LargeCell){heap.large_count, size, (uint8_t)kind, 0};
        heap.large[heap.large_count++] = cell;
        memory = (unsigned char *)cell + LARGE_HEADER;
    }
    heap.allocated += size;
    /* Stale addresses in unused capacity would keep other cells alive. */
    if (kind == SCANNED)
        memset(memory, 0, size);
    return memory;
}

/* Return a cell early when the caller owns its only reference. */
static void release_cell(void *memory) {
    if (!memory)
        return;
    size_t size;
    Page *page = page_of((uintptr_t)memory);
    if (page) {
        size_t index = ((uintptr_t)memory - (uintptr_t)page - page->first) / page->cell_size;
        page->states[index] = CELL_FREE;
        make_available(page, index);
        size = page->cell_size;
    } else {
        LargeCell *cell = (LargeCell *)((unsigned char *)memory - LARGE_HEADER);
        size = cell->size;
        LargeCell *last = heap.large[--heap.large_count];
        heap.large[cell->index] = last;
        last->index = cell->index;
        free(cell);
    }
    heap.allocated -= size < heap.allocated ? size : heap.allocated;
}
