def backward(self, grad_output):
    assert grad_output.numel() == self.numel
    return grad_output.new(grad_output).resize_(self.input_size)
