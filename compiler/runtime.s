.text
.Lprint:
    cmpq $2, %rdx
    je .Lprint_bool
    movq %rax, %rsi
    leaq .Linteger(%rip), %rdi
    xorl %eax, %eax
    jmp printf@PLT
.Lprint_bool:
    leaq .Lfalse_text(%rip), %rdi
    leaq .Ltrue_text(%rip), %rsi
    testq %rax, %rax
    cmovneq %rsi, %rdi
    jmp puts@PLT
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
.section .note.GNU-stack,"",@progbits
