def frac(x: TensorLikeType) -> TensorLikeType:
    return torch.sub(x, torch.trunc(x))
