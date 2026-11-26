def symbolic(g, add_matrix, matrix1, matrix2, beta=1, alpha=1, inplace=False):
    # TODO: test if broadcasting occurred
    return g.op("Gemm", matrix1, matrix2, add_matrix, beta_f=beta, alpha_f=alpha, broadcast_i=True)
