.text
.Lprint:
    cmpq $2, %rdx
    je .Lprint_bool
    cmpq $3, %rdx
    je .Lprint_string
    cmpq $5, %rdx
    je .Lprint_real
    cmpq $1, %rdx
    jne .Lhelper_type
    movq %rax, %rsi
    leaq .Linteger(%rip), %rdi
    xorl %eax, %eax
    jmp printf@PLT
.Lprint_real:
    movq %rax, %xmm0
    leaq .Lreal(%rip), %rdi
    movl $1, %eax
    jmp printf@PLT
.Lprint_string:
    subq $8, %rsp
    movq (%rax), %rdx
    leaq 8(%rax), %rdi
    movq $1, %rsi
    movq stdout(%rip), %rcx
    call fwrite@PLT
    addq $8, %rsp
    movl $10, %edi
    jmp putchar@PLT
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
    movq (%rbx), %r13
    movq (%r12), %rax
    leaq 9(%rax,%r13), %rdi
    call malloc@PLT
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
    call memcpy@PLT
    leaq 8(%r14,%r13), %rdi
    movq (%r12), %rdx
    leaq 8(%r12), %rsi
    call memcpy@PLT
    movq %r14, %rax
    movq $3, %rdx
    popq %r14
    popq %r13
    popq %r12
    popq %rbx
    leave
    ret
.Lcompare_text:
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %r13
    movq (%rdi), %r12
    movq (%rsi), %r13
    movq %r12, %rdx
    cmpq %r13, %rdx
    cmovaq %r13, %rdx
    addq $8, %rdi
    addq $8, %rsi
    call memcmp@PLT
    testl %eax, %eax
    jne .Lcompare_text_done
    cmpq %r13, %r12
    seta %al
    setb %cl
    movzbl %al, %eax
    movzbl %cl, %ecx
    subl %ecx, %eax
.Lcompare_text_done:
    popq %r13
    popq %r12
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
    call memmem@PLT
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
    call memcmp@PLT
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
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %r13
    pushq %r14
    pushq %r15
    movq %r8, %r12
    movq %rax, %r13
    movq %rdx, %r14
    movq (%r12), %r15
    shlq $4, %r15
    leaq 24(%r15), %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq (%r12), %rcx
    incq %rcx
    movq %rcx, (%rax)
    movq %r13, 8(%rax,%r15)
    movq %r14, 16(%rax,%r15)
    leaq 8(%rax), %rdi
    leaq 8(%r12), %rsi
    movq %r15, %rdx
    call memcpy@PLT
    subq $8, %rax
    movq $4, %rdx
    popq %r15
    popq %r14
    popq %r13
    popq %r12
    leave
    ret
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
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %r13
    pushq %r14
    pushq %r15
    movq .Largument_count(%rip), %r12
    movq .Largument_list(%rip), %r13
    movq %r12, %rdi
    shlq $4, %rdi
    addq $8, %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %r12, (%rax)
    movq %rax, %r14
    leaq 8(%rax), %r15
.Largs_next:
    testq %r12, %r12
    je .Largs_done
    movq (%r13), %rdi
    call .Lfrom_c_text
    movq %rax, (%r15)
    movq $3, 8(%r15)
    addq $8, %r13
    addq $16, %r15
    decq %r12
    jmp .Largs_next
.Largs_done:
    movq %r14, %rax
    movq $4, %rdx
    popq %r15
    popq %r14
    popq %r13
    popq %r12
    leave
    ret
.Lfrom_c_text:
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %r13
    movq %rdi, %r12
    call strlen@PLT
    movq %rax, %r13
    leaq 9(%rax), %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %r13, (%rax)
    leaq 8(%rax), %rdi
    movq %r12, %rsi
    leaq 1(%r13), %rdx
    call memcpy@PLT
    subq $8, %rax
    popq %r13
    popq %r12
    leave
    ret
.Ltostr:
    cmpq $3, %rdx
    je .Ltostr_done
    cmpq $2, %rdx
    je .Ltostr_bool
    cmpq $1, %rdx
    jne .Lhelper_type
    subq $40, %rsp
    movq %rax, %rcx
    movq %rsp, %rdi
    movl $32, %esi
    leaq .Linteger_value(%rip), %rdx
    xorl %eax, %eax
    call snprintf@PLT
    movq %rsp, %rdi
    call .Lfrom_c_text
    addq $40, %rsp
    movq $3, %rdx
    ret
.Ltostr_bool:
    leaq .Lfalse_string(%rip), %rcx
    leaq .Ltrue_string(%rip), %rsi
    testq %rax, %rax
    cmovneq %rsi, %rcx
    movq %rcx, %rax
    movq $3, %rdx
.Ltostr_done:
    ret
.Lwarn:
    subq $8, %rsp
    movq stderr(%rip), %rcx
    cmpq $3, %rdx
    je .Lwarn_string
    cmpq $2, %rdx
    je .Lwarn_bool
    cmpq $1, %rdx
    jne .Ltype
    movq %rcx, %rdi
    movq %rax, %rdx
    leaq .Linteger(%rip), %rsi
    xorl %eax, %eax
    call fprintf@PLT
    jmp .Lwarn_done
.Lwarn_bool:
    leaq .Lfalse_text(%rip), %rdi
    leaq .Ltrue_text(%rip), %rsi
    testq %rax, %rax
    cmovneq %rsi, %rdi
    movq %rcx, %rsi
    call fputs@PLT
    jmp .Lwarn_newline
.Lwarn_string:
    movq (%rax), %rdx
    leaq 8(%rax), %rdi
    movl $1, %esi
    call fwrite@PLT
.Lwarn_newline:
    movl $10, %edi
    movq stderr(%rip), %rsi
    call fputc@PLT
.Lwarn_done:
    addq $8, %rsp
    xorq %rdx, %rdx
    ret
.Lexit:
    cmpq $1, %rdx
    jne .Lhelper_type
    cmpq $255, %rax
    ja .Lexit_invalid
    movl %eax, %edi
    jmp exit@PLT
.Lexit_invalid:
    subq $8, %rsp
    leaq .Lexit_text(%rip), %rdi
    jmp .Lerror
.Ldivide:
    cmpq $5, %rdx
    je .Ldivide_real_right
    cmpq $1, %rdx
    jne .Lhelper_type
    cvtsi2sdq %rax, %xmm1
    jmp .Ldivide_left
.Ldivide_real_right:
    movq %rax, %xmm1
.Ldivide_left:
    cmpq $5, %r9
    je .Ldivide_real_left
    cmpq $1, %r9
    jne .Lhelper_type
    cvtsi2sdq %r8, %xmm0
    jmp .Ldivide_numeric
.Ldivide_real_left:
    movq %r8, %xmm0
.Ldivide_numeric:
    pxor %xmm2, %xmm2
    ucomisd %xmm2, %xmm1
    je .Lzero_divisor
    divsd %xmm1, %xmm0
    movq %xmm0, %rax
    movq %rax, %rcx
    shrq $52, %rcx
    andl $0x7ff, %ecx
    cmpl $0x7ff, %ecx
    je .Lnonfinite
    ucomisd %xmm2, %xmm0
    movl $0, %ecx
    cmoveq %rcx, %rax
    movq $5, %rdx
    ret
.Lremainder:
    cmpq $1, %rdx
    jne .Lhelper_type
    cmpq $1, %r9
    jne .Lhelper_type
    testq %rax, %rax
    je .Lzero_divisor
    cmpq $-1, %rax
    je .Lremainder_zero
    movq %rax, %rcx
    movq %r8, %rax
    cqto
    idivq %rcx
    movq %rdx, %rax
    testq %rax, %rax
    je .Lremainder_done
    xorq %rcx, %rdx
    jns .Lremainder_done
    addq %rcx, %rax
    jmp .Lremainder_done
.Lremainder_zero:
    xorl %eax, %eax
.Lremainder_done:
    movq $1, %rdx
    ret
.Lfloor:
    cmpq $1, %rdx
    je .Lfloor_done
    cmpq $5, %rdx
    jne .Lhelper_type
    movq %rax, %xmm0
    subq $8, %rsp
    call floor@PLT
    cvttsd2siq %xmm0, %rax
    movabsq $0x8000000000000000, %rcx
    cmpq %rcx, %rax
    jne .Lfloor_integer
    cvtsi2sdq %rcx, %xmm1
    ucomisd %xmm1, %xmm0
    jne .Loverflow
.Lfloor_integer:
    addq $8, %rsp
    movq $1, %rdx
.Lfloor_done:
    ret
.Lzero_divisor:
    subq $8, %rsp
    leaq .Ldivisor_text(%rip), %rdi
    jmp .Lerror
.Lnonfinite:
    subq $8, %rsp
    leaq .Lnonfinite_text(%rip), %rdi
    jmp .Lerror

.Lget_io_field:
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_io_field@PLT
.Ljoin:
    cmpq $4, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_join@PLT
.Lreadfile:
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_readfile@PLT
.Lcantonum:
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_cantonum@PLT
.Ltonum:
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %rax, %rdi
    jmp lig_native_tonum@PLT
.Lwritefile:
    cmpq $3, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_writefile@PLT
.Lsplit:
    cmpq $3, %r9
    jne .Lhelper_type
    cmpq $3, %rdx
    jne .Lhelper_type
    movq %r8, %rdi
    movq %rax, %rsi
    jmp lig_native_split@PLT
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
.Lmake_range:
    cmpq $1, %rdx
    jne .Lhelper_type
    cmpq $1, %r9
    jne .Lhelper_type
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %r13
    movq %r8, %r12
    xorq %r13, %r13
    cmpq %r12, %rax
    jl .Lrange_allocate
    subq %r12, %rax
    cmpq $9999999, %rax
    ja .Lrange
    leaq 1(%rax), %r13
.Lrange_allocate:
    movq %r13, %rdi
    shlq $4, %rdi
    addq $8, %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %r13, (%rax)
    movq %r13, %rcx
    leaq 8(%rax), %rdi
.Lrange_fill:
    testq %rcx, %rcx
    je .Lvec_copied
    movq %r12, (%rdi)
    movq $1, 8(%rdi)
    incq %r12
    addq $16, %rdi
    decq %rcx
    jmp .Lrange_fill
.Literable_snapshot:
    cmpq $3, %rdx
    je .Ltext_snapshot
    cmpq $4, %rdx
    jne .Lhelper_type
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %r13
    movq %rax, %r12
    movq (%rax), %r13
    shlq $4, %r13
    addq $8, %r13
    movq %r13, %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %rax, %rdi
    movq %r12, %rsi
    movq %r13, %rdx
    call memcpy@PLT
    jmp .Lvec_copied
.Ltext_snapshot:
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %r13
    pushq %r14
    pushq %r15
    leaq 8(%rax), %r12
    call .Lcount
    movq %rax, %r13
    movq %r13, %rdi
    shlq $4, %rdi
    addq $8, %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %r13, (%rax)
    movq %rax, %r14
    leaq 8(%rax), %r15
.Ltext_snapshot_next:
    testq %r13, %r13
    je .Ltext_snapshot_done
    movl $13, %edi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movzbl (%r12), %edx
    movl $1, %ecx
    cmpl $128, %edx
    jb .Ltext_snapshot_copy
    movl $2, %ecx
    cmpl $224, %edx
    jb .Ltext_snapshot_copy
    movl $3, %ecx
    cmpl $240, %edx
    jb .Ltext_snapshot_copy
    movl $4, %ecx
.Ltext_snapshot_copy:
    movq %rcx, (%rax)
    leaq 8(%rax), %rdi
    movq %r12, %rsi
    rep movsb
    movb $0, (%rdi)
    movq %rsi, %r12
    movq %rax, (%r15)
    movq $3, 8(%r15)
    addq $16, %r15
    decq %r13
    jmp .Ltext_snapshot_next
.Ltext_snapshot_done:
    movq %r14, %rax
    movq $4, %rdx
    popq %r15
    popq %r14
    popq %r13
    popq %r12
    leave
    ret
.Lget_item:
    cmpq $6, %r9
    je .Lget_io_field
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
.Lslice_supported:
    pushq %rbp
    movq %rsp, %rbp
    pushq %rbx
    pushq %r12
    pushq %r13
    pushq %r14
    movq %r8, %rbx
    movq %r10, %r12
    movq %rax, %r13
    movq %r9, %r14
    movq %rbx, %rax
    movq %r14, %rdx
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
    jg .Lslice_empty
    cmpq %rax, %r12
    jae .Lslice_error
    cmpq %rax, %r13
    jae .Lslice_error
    cmpq $3, %r14
    je .Lslice_text
    subq %r12, %r13
    incq %r13
    shlq $4, %r12
    leaq 8(%rbx,%r12), %rbx
    jmp .Lslice_make_vector
.Lslice_empty:
    cmpq $3, %r14
    je .Lslice_empty_text
    xorq %r13, %r13
.Lslice_make_vector:
    movq %r13, %rdi
    shlq $4, %rdi
    addq $8, %rdi
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %r13, (%rax)
    movq %rax, %r12
    leaq 8(%rax), %rdi
    movq %rbx, %rsi
    movq %r13, %rdx
    shlq $4, %rdx
    call memcpy@PLT
    movq %r12, %rax
    jmp .Lslice_done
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
    call malloc@PLT
    testq %rax, %rax
    je .Lalloc
    movq %r13, (%rax)
    leaq 8(%rax), %rdi
    movq %r12, %rsi
    movq %r13, %rdx
    call memcpy@PLT
    subq $8, %rax
    movb $0, 8(%rax,%r13)
    jmp .Lslice_done
.Lslice_empty_text:
    leaq .Lempty_text(%rip), %rax
.Lslice_done:
    movq %r14, %rdx
    popq %r14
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
    cmpq $6, %rdx
    je .Lcount_io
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
.Lcount_io:
    movl $2, %eax
    jmp .Lcount_done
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
.Lnot_callable:
    leaq .Lnot_callable_text(%rip), %rdi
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
.p2align 3
.Lempty_text: .quad 0
    .byte 0
.Linteger: .asciz "%ld\n"
.Linteger_value: .asciz "%ld"
.Lreal: .asciz "%.17g\n"
.p2align 3
.Lfalse_string: .quad 5
.Lfalse_text: .asciz "false"
.p2align 3
.Ltrue_string: .quad 4
.Ltrue_text: .asciz "true"
.Ltype_text: .asciz "Error: operand type mismatch\n"
.Loverflow_text: .asciz "Error: integer out of range\n"
.Lundefined_text: .asciz "Error: name is not defined\n"
.Lnot_callable_text: .asciz "Error: value is not callable\n"
.Lreadonly_text: .asciz "Error: iteration variable is read-only\n"
.Lrange_text: .asciz "Error: range is too large\n"
.Larity_text: .asciz "Error: no matching function signature\n"
.Lvoid_text: .asciz "Error: expression produced no value\n"
.Lreturn_text: .asciz "Error: return outside a function\n"
.Lalloc_text: .asciz "Error: memory allocation failed\n"
.Lindex_text: .asciz "Error: index out of range\n"
.Lexit_text: .asciz "Error: exit status must be between 0 and 255\n"
.Ldivisor_text: .asciz "Error: division by zero\n"
.Lnonfinite_text: .asciz "Error: non-finite result\n"
.bss
.p2align 3
.Largument_count: .zero 8
.Largument_list: .zero 8
.section .note.GNU-stack,"",@progbits
