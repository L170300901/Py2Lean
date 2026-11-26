def backward(ctx, grad_output):
    input, output = ctx.saved_variables
    if ctx.dim is not None and ctx.keepdim is False and input.dim() != 1:
        grad_output = grad_output.unsqueeze(ctx.dim)
        output = output.unsqueeze(ctx.dim)

    if ctx.p == 2:
        grad_input = input.mul(grad_output).div(output)
    else:
        input_pow = input.abs().pow(ctx.p - 2)
        output_pow = output.pow(ctx.p - 1)
        grad_input = input.mul(input_pow).mul(grad_output).div(output_pow)

    # Special case at 0 where we return a subgradient containing 0
    grad_input.masked_fill_(output == 0, 0)

    return grad_input, None, None, None
