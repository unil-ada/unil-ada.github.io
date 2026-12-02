"""Black-Scholes prices and greeks for European options (vendored for PS6).

Adapted from the lecture-10 finance demo. `cp` selects the contract:
+1 for a call, -1 for a put. All rates are continuously compounded and
`div` is a continuous dividend yield q.
"""

import numpy as np
import scipy.stats as st


def bsformula(cp, s, k, rf, t, v, div):
    """Return (price, delta, vega) of a European option under Black-Scholes.

    cp: +1 call / -1 put; s: spot; k: strike; rf: risk-free rate;
    t: time to maturity; v: volatility; div: continuous dividend yield.
    """
    d1 = (np.log(s / k) + (rf - div + 0.5 * v * v) * t) / (v * np.sqrt(t))
    d2 = d1 - v * np.sqrt(t)
    price = cp * s * np.exp(-div * t) * st.norm.cdf(cp * d1) - cp * k * np.exp(-rf * t) * st.norm.cdf(cp * d2)
    delta = cp * np.exp(-div * t) * st.norm.cdf(cp * d1)
    vega = s * np.exp(-div * t) * np.sqrt(t) * st.norm.pdf(d1)
    return price, delta, vega
