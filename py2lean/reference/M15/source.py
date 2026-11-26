def sample(self, sample_shape=torch.Size()):
    sample_shape = self._extended_shape(sample_shape)
    param_shape = sample_shape + torch.Size((self._num_events,))
    probs = self.probs.expand(param_shape)
    probs_2d = probs.reshape(-1, self._num_events)
    sample_2d = torch.multinomial(probs_2d, 1, True)
    return sample_2d.reshape(sample_shape)
