def __init__(self, optimizer, start_factor=1.0 / 3, end_factor=1.0, total_iters=5, last_epoch=-1,
             verbose=False):
    if start_factor > 1.0 or start_factor <= 0:
        raise ValueError('Starting multiplicative factor expected to be greater than 0 and less or equal to 1.')

    if end_factor > 1.0 or end_factor < 0:
        raise ValueError('Ending multiplicative factor expected to be between 0 and 1.')

    self.start_factor = start_factor
    self.end_factor = end_factor
    self.total_iters = total_iters
    super(LinearLR, self).__init__(optimizer, last_epoch, verbose)
