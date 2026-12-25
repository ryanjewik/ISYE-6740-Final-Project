"""Models written by hand for the course: logistic regression and half-life regression,
both fit by maximizing the Bernoulli log-likelihood with gradient ascent.

Every model predicts p_i = P(recall on review i), so they share one test set and metrics.
"""
import numpy as np

EPS = 1e-6
LN2 = np.log(2.0)


def log_loss(y, p):
    p = np.clip(p, EPS, 1 - EPS)
    return -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))


def brier(y, p):
    return np.mean((p - y) ** 2)


def auc(y, p):
    """Probability a random recalled review scores above a random forgotten one (ties count half)."""
    y = np.asarray(y)
    order = np.argsort(p, kind="mergesort")
    ranks = np.empty(len(p))
    sp = np.asarray(p)[order]
    # average ranks for ties
    i = 0
    while i < len(sp):
        j = i
        while j + 1 < len(sp) and sp[j + 1] == sp[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    n1, n0 = y.sum(), len(y) - y.sum()
    return (ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


class Standardizer:
    def fit(self, X):
        self.mu, self.sd = X.mean(0), X.std(0)
        self.sd[self.sd == 0] = 1.0
        return self

    def transform(self, X):
        return np.column_stack([np.ones(len(X)), (X - self.mu) / self.sd])


class LogisticRegressionGD:
    """p = sigmoid(theta' x).  Gradient of the log-likelihood: sum_i (y_i - p_i) x_i.

    A small L2 penalty (lam) keeps the optimum finite even if the data are separable,
    so batch gradient ascent on the concave objective converges to a unique maximum.
    """

    def __init__(self, lam=1e-2, lr=0.5, iters=5000, tol=1e-9, method="gd"):
        self.lam, self.lr, self.iters, self.tol, self.method = lam, lr, iters, tol, method

    def fit(self, X, y):
        self.scaler = Standardizer().fit(X)
        Z = self.scaler.transform(X)
        n, d = Z.shape
        theta = np.zeros(d)
        penalty_mask = np.r_[0.0, np.ones(d - 1)]  # don't shrink the intercept
        if self.method == "newton":
            # Newton's method: theta += (Z'WZ/n + lam*M)^-1 * gradient, W = diag(p(1-p)).
            # Converges exactly in a few steps even when features are correlated, which plain
            # gradient ascent does slowly; used for the hypothesis-test refits.
            for _ in range(50):
                p = 1 / (1 + np.exp(-Z @ theta))
                grad = Z.T @ (y - p) / n - self.lam * penalty_mask * theta
                H = (Z * (p * (1 - p))[:, None]).T @ Z / n + self.lam * np.diag(penalty_mask)
                step = np.linalg.solve(H + 1e-10 * np.eye(d), grad)
                theta += step
                if np.max(np.abs(step)) < 1e-10:
                    break
            self.theta = theta
            self.loglik = -log_loss(y, self.predict(X)) * n
            return self
        prev = np.inf
        for _ in range(self.iters):
            p = 1 / (1 + np.exp(-Z @ theta))
            grad = Z.T @ (y - p) / n - self.lam * penalty_mask * theta
            theta += self.lr * grad
            obj = -log_loss(y, p) - 0.5 * self.lam * np.sum(penalty_mask * theta ** 2)
            if abs(obj - prev) < self.tol:
                break
            prev = obj
        self.theta = theta
        self.loglik = -log_loss(y, self.predict(X)) * n
        return self

    def predict(self, X):
        return 1 / (1 + np.exp(-self.scaler.transform(X) @ self.theta))


class HalfLifeRegression:
    """Settles & Meeder (2016) half-life regression, fit by maximum likelihood.

    p_i = 2^(-dt_i / h_i),  h_i = 2^(theta' x_i)   (h in days)
    d log-lik / d theta = sum_i (y_i - p_i) / (1 - p_i) * (ln 2)^2 * (dt_i / h_i) * x_i
    The objective isn't concave in theta, so we start from h = 1 day and use Adam.
    """

    def __init__(self, lam=1e-2, lr=0.05, iters=4000):
        self.lam, self.lr, self.iters = lam, lr, iters

    def _p(self, Z, dt, theta):
        h = 2.0 ** np.clip(Z @ theta, -12, 12)
        return np.clip(2.0 ** (-dt / h), EPS, 1 - EPS), h

    def fit(self, X, dt, y):
        self.scaler = Standardizer().fit(X)
        Z = self.scaler.transform(X)
        n, d = Z.shape
        theta = np.zeros(d)
        theta[0] = np.log2(max(np.median(dt), 0.1))  # start the half-life at the median gap
        mask = np.r_[0.0, np.ones(d - 1)]
        m = np.zeros(d); v = np.zeros(d); b1, b2 = 0.9, 0.999
        for t in range(1, self.iters + 1):
            p, h = self._p(Z, dt, theta)
            g = Z.T @ ((y - p) / (1 - p) * LN2 ** 2 * dt / h) / n - self.lam * mask * theta
            m = b1 * m + (1 - b1) * g
            v = b2 * v + (1 - b2) * g ** 2
            theta += self.lr * (m / (1 - b1 ** t)) / (np.sqrt(v / (1 - b2 ** t)) + 1e-8)
        self.theta = theta
        return self

    def predict(self, X, dt):
        return self._p(self.scaler.transform(X), dt, self.theta)[0]

    def half_life(self, X):
        return 2.0 ** (self.scaler.transform(X) @ self.theta)


class PriorLogistic:
    """Logistic regression on RAW features (fixed transforms, no per-dataset scaling, so a
    coefficient means the same thing in both datasets), with a Gaussian prior:

        maximize  mean_w loglik(theta) - (lam / 2) * || theta - theta_prior ||^2

    lam = 0 fits your data alone; large lam returns theta_prior (the population fit).
    This is MAP estimation with a N(theta_prior, I / (n lam)) prior. Fit by Newton's method.
    Rows can carry weights, so a Duolingo session with 3 of 4 correct is 3 ones and 1 zero.
    """

    def __init__(self, lam=0.0, prior=None):
        self.lam, self.prior = lam, prior

    @staticmethod
    def design(X):
        return np.column_stack([np.ones(len(X)), X])

    def fit(self, X, y, w=None):
        Z = self.design(X)
        n, d = Z.shape
        w = np.ones(n) if w is None else np.asarray(w, float)
        w = w / w.sum()
        prior = np.zeros(d) if self.prior is None else self.prior

        def objective(t):
            s = Z @ t  # log-likelihood written stably: y*s - log(1 + e^s)
            return np.sum(w * (y * s - np.logaddexp(0, s))) - 0.5 * self.lam * np.sum((t - prior) ** 2)

        theta = prior.copy()
        obj = objective(theta)
        for _ in range(100):
            p = 1 / (1 + np.exp(-np.clip(Z @ theta, -35, 35)))
            grad = Z.T @ (w * (y - p)) - self.lam * (theta - prior)
            H = (Z * (w * p * (1 - p))[:, None]).T @ Z + (self.lam + 1e-8) * np.eye(d)
            step = np.linalg.solve(H, grad)
            t = 1.0  # damped Newton: halve the step until the objective improves
            while objective(theta + t * step) < obj - 1e-12 and t > 1e-8:
                t /= 2
            theta = theta + t * step
            new = objective(theta)
            if abs(new - obj) < 1e-12:
                break
            obj = new
        self.theta = theta
        return self

    def predict(self, X):
        return 1 / (1 + np.exp(-self.design(X) @ self.theta))


def _row_loss(y, p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def paired_bootstrap(y, p_a, p_b, groups=None, B=2000, seed=0):
    """95% interval for log loss(A) - log loss(B); negative means A is better.

    With `groups` (one id per row, e.g. the item), whole items are resampled together,
    since reviews of the same item aren't independent.
    """
    rng = np.random.default_rng(seed)
    y = np.asarray(y)
    diff = _row_loss(y, p_a) - _row_loss(y, p_b)
    if groups is None:
        idx = rng.integers(0, len(y), size=(B, len(y)))
        boots = diff[idx].mean(1)
    else:
        codes, uniq = pd_codes(groups)
        sums = np.bincount(codes, weights=diff, minlength=len(uniq))
        cnts = np.bincount(codes, minlength=len(uniq)).astype(float)
        pick = rng.integers(0, len(uniq), size=(B, len(uniq)))
        boots = sums[pick].sum(1) / cnts[pick].sum(1)
    return diff.mean(), np.percentile(boots, 2.5), np.percentile(boots, 97.5)


def pd_codes(groups):
    uniq, codes = np.unique(np.asarray(groups), return_inverse=True)
    return codes, uniq


def item_bootstrap_indices(groups, B, seed=0):
    """Row indices for B cluster-bootstrap samples that resample whole items."""
    rng = np.random.default_rng(seed)
    codes, uniq = pd_codes(groups)
    rows_by_item = [np.flatnonzero(codes == k) for k in range(len(uniq))]
    for _ in range(B):
        pick = rng.integers(0, len(uniq), size=len(uniq))
        yield np.concatenate([rows_by_item[k] for k in pick])
