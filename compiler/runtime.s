.text
.Lprint:
    cmpq $2, %rdx
    je .Lprint_bool
    cmpq $3, %rdx
    je .Lprint_string
    cmpq $1, %rdx
    jne .Lhelper_type
    movq %rax, %rsi
    leaq .Linteger(%rip), %rdi
    xorl %eax, %eax
    jmp printf@PLT
.Lprint_string:
    movq %rax, %rdi
    jmp puts@PLT
.Lprint_bool:
    leaq .Lfalse_text(%rip), %rdi
    leaq .Ltrue_text(%rip), %rsi
    testq %rax, %rax
    cmovneq %rsi, %rdi
    jmp puts@PLT
.Lconcat:
    pushq %rbp
    movq %rsp, %rbp
    pushq %rbx
    pushq %r12
    pushq %r13
    pushq %r14
    movq %r8, %rbx
    movq %rax, %r12
    movq %rbx, %rdi
    call strlen@PLT
    movq %rax, %r13
    movq %r12, %rdi
    call strlen@PLT
    leaq 1(%rax,%r13), %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %rax, %r14
    movq %rax, %rdi
    movq %rbx, %rsi
    movq %r13, %rdx
    call memcpy@PLT
    leaq (%r14,%r13), %rdi
    movq %r12, %rsi
    call strcpy@PLT
    movq %r14, %rax
    movq $3, %rdx
    popq %r14
    popq %r13
    popq %r12
    popq %rbx
    leave
    ret
.Lmake_vec:
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %r13
    movq %rdi, %r12
    movq %rsi, %r13
    movq %r13, %rdi
    shlq $4, %rdi
    addq $8, %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %r13, (%rax)
    leaq 8(%rax), %rdi
    movq %r13, %rcx
.Lvec_copy:
    testq %rcx, %rcx
    je .Lvec_copied
    decq %rcx
    movq %rcx, %rsi
    shlq $4, %rsi
    movq (%r12,%rsi), %r8
    movq 8(%r12,%rsi), %r9
    movq %r8, (%rdi)
    movq %r9, 8(%rdi)
    addq $16, %rdi
    jmp .Lvec_copy
.Lvec_copied:
    movq $4, %rdx
    popq %r13
    popq %r12
    leave
    ret
.Lget_vec:
    subq $8, %rsp
    call .Lvec_position
    addq $8, %rsp
    movq 8(%rax), %rdx
    movq (%rax), %rax
    ret
.Lvec_position:
    cmpq $4, %r9
    jne .Lhelper_type
    cmpq $1, %rdx
    jne .Lhelper_type
    movq (%r8), %rcx
    testq %rax, %rax
    jns .Lcheck_index
    addq %rcx, %rax
.Lcheck_index:
    cmpq %rcx, %rax
    jae .Lhelper_index
    shlq $4, %rax
    leaq 8(%r8,%rax), %rax
    ret
.Lcount:
    cmpq $4, %rdx
    je .Lcount_vector
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rcx
    xorq %rax, %rax
.Lcount_text:
    movzbl (%rcx), %esi
    testl %esi, %esi
    je .Lcount_done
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
.Lhelper_index:
    subq $8, %rsp
    leaq .Lindex_text(%rip), %rdi
    jmp .Lerror
.Lhelper_type:
    subq $8, %rsp
    jmp .Ltype
.Lalloc:
    leaq .Lalloc_text(%rip), %rdi
    jmp .Lerror
.Ltype:
    leaq .Ltype_text(%rip), %rdi
    jmp .Lerror
.Loverflow:
    leaq .Loverflow_text(%rip), %rdi
    jmp .Lerror
.Lundefined:
    leaq .Lundefined_text(%rip), %rdi
    jmp .Lerror
.Lreadonly:
    leaq .Lreadonly_text(%rip), %rdi
    jmp .Lerror
.Lrange:
    leaq .Lrange_text(%rip), %rdi
    jmp .Lerror
.Larity:
    leaq .Larity_text(%rip), %rdi
    jmp .Lerror
.Lvoid:
    leaq .Lvoid_text(%rip), %rdi
    jmp .Lerror
.Lreturn:
    leaq .Lreturn_text(%rip), %rdi
.Lerror:
    movq stderr(%rip), %rsi
    call fputs@PLT
    movl $1, %edi
    call exit@PLT
    ud2
.section .rodata
.Linteger: .asciz "%ld\n"
.Lfalse_text: .asciz "false"
.Ltrue_text: .asciz "true"
.Ltype_text: .asciz "Error: operand type mismatch\n"
.Loverflow_text: .asciz "Error: integer out of range\n"
.Lundefined_text: .asciz "Error: name is not defined\n"
.Lreadonly_text: .asciz "Error: iteration variable is read-only\n"
.Lrange_text: .asciz "Error: range is too large\n"
.Larity_text: .asciz "Error: no matching function signature\n"
.Lvoid_text: .asciz "Error: expression produced no value\n"
.Lreturn_text: .asciz "Error: return outside a function\n"
.Lalloc_text: .asciz "Error: memory allocation failed\n"
.Lindex_text: .asciz "Error: index out of range\n"
.section .note.GNU-stack,"",@progbits
