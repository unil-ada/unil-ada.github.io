"""Data containers and splits for Problem Set 5.

One class, `Data`, holds a train / test / validation split and knows how
to build three datasets:

* `random_data_with_f`  -- uniform points in [0, 1]^D labelled by a test
  function (Exercise 1);
* `load_digits`         -- the 8x8 handwritten-digit images that ship
  with scikit-learn (Exercise 2);
* `load_crypto`         -- lagged windows of the Coinbase BTC/USD
  minute series in `data/coinbase.csv` (Exercise 4).

Two rules are enforced everywhere, because everything downstream depends
on them:

1. **The three splits are disjoint.** The index sets are built once, by
   permuting (or, for the time series, by cutting chronologically) and
   then *slicing*, and every array is indexed with the same sets. They
   are kept on the object as `idx_tr` / `idx_te` / `idx_va` so the
   notebook can certify the disjointness itself.
2. **Any scaling is fitted on the training split only.** Using the mean
   and standard deviation of the whole sample leaks information from the
   test set into the training features -- a look-ahead bias that is
   especially poisonous for the price series.
"""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn import datasets

DATA_DIR = Path(__file__).resolve().parent / "data"


def split_indices(n, seed=0, frac_train=0.8, frac_test=0.1, shuffle=True):
    """Return three disjoint index arrays covering `range(n)` exactly.

    With `shuffle=False` the split is chronological: the first 80 % of the
    rows are training, the next 10 % test, the rest validation. That is the
    only defensible split for a time series.
    """
    ind = np.arange(n)
    if shuffle:
        ind = np.random.default_rng(seed).permutation(ind)
    n_tr = int(np.ceil(n * frac_train))
    n_te = n_tr + int(np.ceil(n * frac_test))
    return ind[:n_tr], ind[n_tr:n_te], ind[n_te:]


class Data:
    """A train / test / validation split, plus the indices that made it."""

    def __init__(self):
        self.X_tr = self.X_te = self.X_va = None
        self.y_tr = self.y_te = self.y_va = None
        self.idx_tr = self.idx_te = self.idx_va = None
        # de-standardisation constants for the price series
        self.price_mean = None
        self.price_std = None

    # ------------------------------------------------------------------
    # Exercise 1: synthetic regression data
    # ------------------------------------------------------------------
    def random_data_with_f(self, f, D, N=1000, n=1000, v=1000, seed=12345):
        """Sample `N` training, `n` test and `v` validation points in [0,1]^D.

        The three samples are drawn from *independent* streams, so they are
        disjoint with probability one. The test and validation sets are drawn
        from a seed that does not depend on `N`: a convergence study only
        means something if the error is measured on the *same* points as the
        training-set size grows.
        """
        N, n, v = int(np.round(N)), int(n), int(v)
        rng_tr = np.random.default_rng([seed, N])
        rng_fixed = np.random.default_rng([seed, 999])

        self.X_tr = rng_tr.uniform(0.0, 1.0, size=(N, D))
        self.X_te = rng_fixed.uniform(0.0, 1.0, size=(n, D))
        self.X_va = rng_fixed.uniform(0.0, 1.0, size=(v, D))

        self.y_tr = np.asarray(f(self.X_tr), dtype=float).reshape(-1, 1)
        self.y_te = np.asarray(f(self.X_te), dtype=float).reshape(-1, 1)
        self.y_va = np.asarray(f(self.X_va), dtype=float).reshape(-1, 1)

        self.idx_tr = np.arange(N)
        self.idx_te = np.arange(n)
        self.idx_va = np.arange(v)
        return self

    # ------------------------------------------------------------------
    # Exercise 2: handwritten digits
    # ------------------------------------------------------------------
    def load_digits(self, seed=0):
        """scikit-learn's 8x8 digits: 1797 images, 64 features, 10 classes.

        Features are standardised with the *training* mean and standard
        deviation; labels are one-hot encoded.
        """
        raw = datasets.load_digits()
        X = raw["data"].astype(float)
        y = pd.get_dummies(raw["target"]).to_numpy().astype(float)

        self.idx_tr, self.idx_te, self.idx_va = split_indices(
            len(y), seed=seed, shuffle=True
        )

        mu = X[self.idx_tr].mean(axis=0)
        sd = X[self.idx_tr].std(axis=0) + 1e-5
        X = (X - mu) / sd

        self.X_tr, self.X_te, self.X_va = X[self.idx_tr], X[self.idx_te], X[self.idx_va]
        self.y_tr, self.y_te, self.y_va = y[self.idx_tr], y[self.idx_te], y[self.idx_va]
        self.labels_te = raw["target"][self.idx_te]
        return self

    # keep the historical name working
    load_mnist = load_digits

    # ------------------------------------------------------------------
    # Exercise 4: the Coinbase minute series
    # ------------------------------------------------------------------
    def load_crypto(self, lag=10, n_minutes=20000, step=1, target="level", csv=None):
        """Lagged windows of the BTC/USD minute price.

        `target="level"`  -- predict the price at t from the `lag` previous
                             prices (all z-scored with training statistics).
        `target="return"` -- predict the log return at t from the `lag`
                             previous log returns.

        `step` keeps every `step`-th minute, so `step=5` turns the series
        into five-minute bars. The minute bars in this file are smoothed
        (mid-prices interpolated onto a regular grid), which leaves a large
        positive first-order autocorrelation in the minute returns; it is
        gone by the five-minute horizon.

        The split is chronological, so no future minute is ever used to
        predict a past one, and the z-scores use the training window only.
        """
        assert target in ("level", "return"), "target must be 'level' or 'return'"
        path = Path(csv) if csv is not None else DATA_DIR / "coinbase.csv"
        df = pd.read_csv(path).dropna()
        price = df["USD"].to_numpy(dtype=float)
        if n_minutes is not None:
            price = price[-int(n_minutes):]
        if step > 1:
            price = price[::int(step)]

        if target == "level":
            series = price
        else:
            series = np.diff(np.log(price))  # log returns, one shorter

        # windows: row i is [s_i, ..., s_{i+lag-1}] -> s_{i+lag}
        n_rows = len(series) - lag
        idx = np.arange(n_rows)[:, None] + np.arange(lag + 1)[None, :]
        windows = series[idx]

        self.idx_tr, self.idx_te, self.idx_va = split_indices(
            n_rows, shuffle=False
        )

        # scale with training statistics only
        train_block = windows[self.idx_tr]
        self.price_mean = float(train_block.mean())
        self.price_std = float(train_block.std())
        windows = (windows - self.price_mean) / self.price_std

        X = windows[:, :-1].reshape(n_rows, lag, 1)
        y = windows[:, -1].reshape(-1, 1)

        self.X_tr, self.X_te, self.X_va = X[self.idx_tr], X[self.idx_te], X[self.idx_va]
        self.y_tr, self.y_te, self.y_va = y[self.idx_tr], y[self.idx_te], y[self.idx_va]
        return self

    # ------------------------------------------------------------------
    def sizes(self):
        return {
            "train": len(self.idx_tr),
            "test": len(self.idx_te),
            "validation": len(self.idx_va),
        }
