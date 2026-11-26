def backward(self, grad_output):
    assert grad_output.numel() == self.numel
    return grad_output.contiguous().view(self.input_size)
