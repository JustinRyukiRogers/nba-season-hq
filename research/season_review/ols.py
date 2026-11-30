"""Least squares without numpy (none installed)."""
def solve(A, b):
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c and M[c][c]:
                f = M[r][c] / M[c][c]
                M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]

def ols(X, y, w=None):
    """X: list of feature lists (constant added), y: targets -> coefficients."""
    X = [[1.0] + list(x) for x in X]
    w = w or [1.0] * len(y)
    k = len(X[0])
    A = [[sum(wi * xi[a] * xi[b] for xi, wi in zip(X, w)) for b in range(k)] for a in range(k)]
    v = [sum(wi * xi[a] * yi for xi, yi, wi in zip(X, y, w)) for a in range(k)]
    return solve(A, v)

def predict(beta, x):
    return beta[0] + sum(b * v for b, v in zip(beta[1:], x))
