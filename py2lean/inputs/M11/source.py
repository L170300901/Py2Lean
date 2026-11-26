def backward(ctx, grad_output):
    if ctx.dim is None:
        input, = ctx.saved_variables
        if ctx.p == 2:
            scale_v = (grad_output / ctx.norm).expand_as(input)
            return input.mul(scale_v), None, None, None
        else:
            pow = input.abs().pow(ctx.p - 2)
            scale_v = (grad_output / ctx.norm ** (ctx.p - 1)).expand_as(input)
            return input.mul(pow).mul(scale_v), None, None, None
    else:
        input, output = ctx.saved_variables

        if ctx.keepdim is False and input.dim() != 1:
            grad_output = grad_output.unsqueeze(ctx.dim)
            output = output.unsqueeze(ctx.dim)

        big_grad_output = grad_output.expand_as(input)
        if ctx.p == 2:
            big_output = output.expand_as(input)
            return input.mul(big_grad_output).div(big_output), None, None, None
        else:
            pow = input.abs().pow(ctx.p - 2)
            big_output = output.pow(ctx.p - 1).expand_as(input)
            return input.mul(pow).mul(big_grad_output).div(big_output), None, None, None
