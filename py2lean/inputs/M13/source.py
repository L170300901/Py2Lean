def log_abs_det_jacobian(self, x, y):
    return -(y.reciprocal() + (1 - y).reciprocal()).log()
