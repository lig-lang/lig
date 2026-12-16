.text
.macro lig_builtin name, arity
.Lbuiltin_\name:
    .if \arity == 2
        movq (%rdi), %r8
        movq 8(%rdi), %r9
        addq $16, %rdi
    .endif
    .if \arity >= 1
        movq (%rdi), %rax
        movq 8(%rdi), %rdx
    .endif
    jmp .L\name
.endm
lig_builtin args, 0
lig_builtin count, 1
lig_builtin exit, 1
lig_builtin floor, 1
lig_builtin readfile, 1
lig_builtin readlines, 1
lig_builtin exists, 1
lig_builtin tonum, 1
lig_builtin cantonum, 1
lig_builtin veccopy, 1
lig_builtin objcopy, 1
lig_builtin ceil, 1
lig_builtin round, 1
lig_builtin abs, 1
lig_builtin sqrt, 1
lig_builtin append, 2
lig_builtin contains, 2
lig_builtin startswith, 2
lig_builtin endswith, 2
lig_builtin writefile, 2
lig_builtin appendfile, 2
lig_builtin split, 2
lig_builtin join, 2
.Lconcat:
    pushq %rbp
    movq %rsp, %rbp
    pushq %rbx
    pushq %r12
    pushq %r13
    pushq %r14
    movq %r8, %rbx
    movq %rax, %r12
    movq (%rbx), %r13
    movq (%r12), %rax
    leaq 9(%rax,%r13), %rdi
    call lig_native_malloc
    testq %rax, %rax
    je .Lalloc
    movq %rax, %r14
    movq (%r12), %rax
    addq %r13, %rax
    movq %rax, (%r14)
    movb $0, 8(%r14,%rax)
    leaq 8(%r14), %rdi
    leaq 8(%rbx), %rsi
    movq %r13, %rdx
    call lig_native_memcpy
    leaq 8(%r14,%r13), %rdi
    movq (%r12), %rdx
    leaq 8(%r12), %rsi
    call lig_native_memcpy
    movq %r14, %rax
    movq $3, %rdx
    popq %r14
    popq %r13
    popq %r12
    popq %rbx
    leave
    ret
.Lcontains:
    cmpq $3, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq (%r8), %rsi
    leaq 8(%r8), %rdi
    movq (%rax), %rcx
    leaq 8(%rax), %rdx
    subq $8, %rsp
    call lig_native_memmem
    addq $8, %rsp
    testq %rax, %rax
    setne %al
    movzbq %al, %rax
    movq $2, %rdx
    ret
.Lstartswith:
    xorl %ecx, %ecx
    jmp .Ltext_edge
.Lendswith:
    movl $1, %ecx
.Ltext_edge:
    cmpq $3, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq (%r8), %rdi
    movq (%rax), %rdx
    subq %rdx, %rdi
    jb .Ltext_no_match
    testl %ecx, %ecx
    cmoveq %rcx, %rdi
    leaq 8(%r8,%rdi), %rdi
    leaq 8(%rax), %rsi
    subq $8, %rsp
    call lig_native_memcmp
    addq $8, %rsp
    testl %eax, %eax
    sete %al
    movzbq %al, %rax
    movq $2, %rdx
    ret
.Ltext_no_match:
    xorl %eax, %eax
    movq $2, %rdx
    ret
.Lappend:
    cmpq $3, %r9
    je .Lappend_character
    cmpq $4, %r9
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_vec_append
.Lappend_character:
    cmpq $3, %rdx
    jne .Lhelper_type
    pushq %r8
    pushq %rax
    subq $8, %rsp
    call .Lcount
    addq $8, %rsp
    cmpq $1, %rax
    popq %rax
    popq %r8
    jne .Lhelper_type
    jmp .Lconcat
.Largs:
    movq .Largument_count(%rip), %rdi
    movq .Largument_list(%rip), %rsi
    jmp lig_native_args
.Lexit:
    cmpq $1, %rdx
    jne .Lhelper_type
    cmpq $255, %rax
    ja .Lexit_invalid
    movl %eax, %edi
    jmp lig_native_exit
.Lexit_invalid:
    subq $8, %rsp
    leaq .Lexit_text(%rip), %rdi
    jmp .Lerror
.Larithmetic:
    movq %rdx, %rcx
    movq %rax, %rdx
    movq %r8, %rdi
    movq %r9, %rsi
    movl %r10d, %r8d
    jmp lig_native_arithmetic
.Lcompare_values:
    movq %rdx, %rcx
    movq %rax, %rdx
    movq %r8, %rdi
    movq %r9, %rsi
    movl %r10d, %r8d
    jmp lig_native_compare
.Lfloor:
    movl $'f', %ecx
    jmp .Lnumeric_unary
.Lceil:
    movl $'c', %ecx
    jmp .Lnumeric_unary
.Lround:
    movl $'r', %ecx
    jmp .Lnumeric_unary
.Labs:
    movl $'a', %ecx
    jmp .Lnumeric_unary
.Lsqrt:
    movl $'s', %ecx
.Lnumeric_unary:
    movq %rax, %rdi
    movq %rdx, %rsi
    movl %ecx, %edx
    jmp lig_native_numeric_unary
.Lobjcopy:
    cmpq $6, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_objcopy
.Lveccopy:
    cmpq $4, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_veccopy
.Ljoin:
    cmpq $4, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_join
.Lreadfile:
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_readfile
.Lexists:
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_exists
.Lreadlines:
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_readlines
.Lcantonum:
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_cantonum
.Ltonum:
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_tonum
.Lwritefile:
    cmpq $3, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_writefile
.Lappendfile:
    cmpq $3, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_appendfile
.Lsplit:
    cmpq $3, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_split
.Lmake_vec:
    jmp lig_native_vec_from_stack
.Literable_snapshot:
    cmpq $4, %rdx
    je .Lveccopy
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_text_snapshot
.Lget_item:
    cmpq $3, %r9
    jne .Lget_vec
    movq %rax, %r10
    movq %rdx, %r11
    jmp .Lslice_value
.Lslice_value:
    cmpq $1, %rdx
    jne .Lhelper_type
    cmpq $1, %r11
    jne .Lhelper_type
    cmpq $3, %r9
    je .Lslice_supported
    cmpq $4, %r9
    jne .Lhelper_type
    movq %r8, %rdi
    movq %r10, %rsi
    movq %rax, %rdx
    jmp lig_native_vec_slice
.Lslice_supported:
    pushq %rbp
    movq %rsp, %rbp
    pushq %rbx
    pushq %r12
    pushq %r13
    subq $8, %rsp
    movq %r8, %rbx
    movq %r10, %r12
    movq %rax, %r13
    movq %rbx, %rax
    movq $3, %rdx
    call .Lcount
    testq %r12, %r12
    jns .Lslice_first_ready
    addq %rax, %r12
.Lslice_first_ready:
    testq %r13, %r13
    jns .Lslice_last_ready
    addq %rax, %r13
.Lslice_last_ready:
    cmpq %r13, %r12
    jg .Lslice_empty_text
    cmpq %rax, %r12
    jae .Lslice_error
    cmpq %rax, %r13
    jae .Lslice_error
.Lslice_text:
    leaq 8(%rbx), %rdi
    movq %r12, %rcx
    call .Ltext_position
    movq %rax, %r12
    leaq 8(%rbx), %rdi
    leaq 1(%r13), %rcx
    call .Ltext_position
    subq %r12, %rax
    movq %rax, %r13
    leaq 9(%rax), %rdi
    call lig_native_malloc
    testq %rax, %rax
    je .Lalloc
    movq %r13, (%rax)
    leaq 8(%rax), %rdi
    movq %r12, %rsi
    movq %r13, %rdx
    call lig_native_memcpy
    subq $8, %rax
    movb $0, 8(%rax,%r13)
    jmp .Lslice_done
.Lslice_empty_text:
    leaq .Lempty_text(%rip), %rax
.Lslice_done:
    movq $3, %rdx
    addq $8, %rsp
    popq %r13
    popq %r12
    popq %rbx
    leave
    ret
.Lslice_error:
    leaq .Lindex_text(%rip), %rdi
    jmp .Lerror
.Ltext_position:
    movq %rdi, %rax
    testq %rcx, %rcx
    je .Ltext_position_done
.Ltext_position_next:
    incq %rax
    movzbl (%rax), %edx
    andl $192, %edx
    cmpl $128, %edx
    je .Ltext_position_next
    decq %rcx
    jne .Ltext_position_next
.Ltext_position_done:
    ret
.Lget_vec:
    cmpq $4, %r9
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_vec_get
.Lcount:
    cmpq $4, %rdx
    je .Lcount_vector
    cmpq $3, %rdx
    jne .Lhelper_type
    leaq 8(%rax), %rcx
    movq (%rax), %r8
    addq %rcx, %r8
    xorq %rax, %rax
.Lcount_text:
    cmpq %r8, %rcx
    je .Lcount_done
    movzbl (%rcx), %esi
    andl $192, %esi
    cmpl $128, %esi
    je .Lcount_advance
    incq %rax
.Lcount_advance:
    incq %rcx
    jmp .Lcount_text
.Lcount_vector:
    movq (%rax), %rax
.Lcount_done:
    movq $1, %rdx
    ret
.Lhelper_type:
    subq $8, %rsp
    jmp .Ltype
.Lalloc:
    leaq .Lalloc_text(%rip), %rdi
    jmp .Lerror
.Lexpected_bool:
    leaq .Lexpected_bool_text(%rip), %rdi
    jmp .Lerror
.Ltype:
    leaq .Ltype_text(%rip), %rdi
    jmp .Lerror
.Lundefined:
    leaq .Lundefined_text(%rip), %rdi
    jmp .Lerror
.Lreserved_name:
    leaq .Lreserved_name_text(%rip), %rdi
    jmp .Lerror
.Lreadonly:
    leaq .Lreadonly_text(%rip), %rdi
    jmp .Lerror
.Lvoid:
    leaq .Lvoid_text(%rip), %rdi
    jmp .Lerror
.Lreturn:
    leaq .Lreturn_text(%rip), %rdi
.Lerror:
    call lig_native_fail
    ud2
.if LIG_WINDOWS
    .section .rdata,"dr"
.else
    .section .rodata
.endif
.p2align 3
.Lempty_text: .quad 0
    .byte 0
.Lexpected_bool_text: .asciz "expected bool"
.Ltype_text: .asciz "operand type mismatch"
.Lundefined_text: .asciz "name is not defined"
.Lreserved_name_text: .asciz "name is reserved by another definition"
.Lreadonly_text: .asciz "iteration variable is read-only"
.Lvoid_text: .asciz "expression produced no value"
.Lreturn_text: .asciz "return outside a function"
.Lalloc_text: .asciz "memory allocation failed"
.Lindex_text: .asciz "index out of range"
.Lexit_text: .asciz "exit status must be between 0 and 255"
.bss
.p2align 3
.Largument_count: .zero 8
.Largument_list: .zero 8
.if !LIG_WINDOWS
    .section .note.GNU-stack,"",@progbits
.endif
