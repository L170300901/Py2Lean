def symbolic(g, add_matrix, matrix1, matrix2, alpha=1, beta=1, inplace=False):
    if alpha != 1:
        matrix1 = g.op("Scale", matrix1, scale_f=alpha)
    if beta != 1:
        add_matrix = g.op("Scale", add_matrix, scale_f=beta)
    # TODO: Talk to ONNX about why their FC involves a transpose
    matrix2_t = g.op("Transpose", matrix2)
    return g.op("FC", matrix1, matrix2_t, add_matrix)
