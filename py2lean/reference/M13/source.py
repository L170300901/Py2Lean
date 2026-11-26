def log_abs_det_jacobian(self, x, y):
    return -F.softplus(-x) - F.softplus(x)
