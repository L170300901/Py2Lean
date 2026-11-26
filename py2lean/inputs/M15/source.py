def sample(self, sample_shape=torch.Size()):
    sample_shape = self._extended_shape(sample_shape)
    param_shape = sample_shape + torch.Size((self._num_events,))
    probs = self.probs.expand(param_shape)
    if self.probs.dim() == 1 or self.probs.size(0) == 1:
        probs_2d = probs.view(-1, self._num_events)
    else:
        probs_2d = probs.contiguous().view(-1, self._num_events)
    sample_2d = torch.multinomial(probs_2d, 1, True)
    return sample_2d.contiguous().view(sample_shape)
