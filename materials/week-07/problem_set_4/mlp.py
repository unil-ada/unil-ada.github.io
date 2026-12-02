"""A simple multi-layer perceptron, trained by batch gradient descent.

Structure follows Marsland, *Machine Learning: An Algorithmic
Perspective* (the version distributed with the course), with a few
additions that are documented here:

* the weight initialisation takes a ``seed`` (or an ``rng``), so runs are
  reproducible;
* every output type divides the output delta by ``ndata``, i.e. the loss
  really is the *mean* squared error, so the effective step size no
  longer grows with the size of the training set;
* the softmax delta uses the full softmax Jacobian
  :math:`\\partial o_j/\\partial a_k = o_j(\\delta_{jk} - o_k)`;
* ``nhidden=0`` is allowed and means *no hidden layer*: the inputs are
  wired straight to the output units;
* the hidden activation can be ``'sigmoid'`` (default), ``'tanh'`` or
  ``'linear'`` (the identity, up to the slope ``beta``);
* ``gradients()`` exposes the analytic gradient of ``loss()`` so it can
  be checked against finite differences;
* ``confmat()`` returns the accuracy and labels the confusion matrix
  rows (true class) and columns (predicted class).

Conventions inherited from Marsland: an extra input of **-1** plays the
role of the bias, and ``mlpfwd``/``confmat`` are called with inputs that
already carry that bias column (``mlptrain`` and ``confmat`` add it for
you).

The loss minimised is

.. math::  L = \\frac{1}{2N}\\sum_{n}\\sum_{k} (o_{nk} - t_{nk})^2 .
"""

import numpy as np


def _sigmoid(a):
    """Logistic sigmoid, written so that large |a| cannot overflow."""
    return np.where(a >= 0,
                    1.0 / (1.0 + np.exp(-np.abs(a))),
                    np.exp(-np.abs(a)) / (1.0 + np.exp(-np.abs(a))))


class mlp:
    """A Multi-Layer Perceptron with one (optional) hidden layer."""

    def __init__(self, inputs, targets, nhidden, beta=1, momentum=0.9,
                 outtype='logistic', hidden_activation='sigmoid',
                 seed=None, rng=None):
        """Set the network size and initialise the weights.

        Parameters
        ----------
        inputs, targets : arrays of shape (N, nin) and (N, nout)
            Only their shapes are used here; training happens in
            ``mlptrain``.
        nhidden : int
            Number of hidden units. ``0`` means no hidden layer at all.
        beta : float
            Slope of the activation functions.
        momentum : float
            Fraction of the previous weight update carried over.
        outtype : {'linear', 'logistic', 'softmax'}
            Output-layer activation.
        hidden_activation : {'sigmoid', 'tanh', 'linear'}
            Hidden-layer activation.
        seed, rng : int or numpy Generator
            Reproducible weight initialisation.
        """
        self.nin = np.shape(inputs)[1]
        self.nout = np.shape(targets)[1]
        self.ndata = np.shape(inputs)[0]
        self.nhidden = nhidden

        self.beta = beta
        self.momentum = momentum
        self.outtype = outtype
        self.hidden_activation = hidden_activation

        if outtype not in ('linear', 'logistic', 'softmax'):
            raise ValueError(f"unknown outtype {outtype!r}")
        if hidden_activation not in ('sigmoid', 'tanh', 'linear'):
            raise ValueError(f"unknown hidden_activation {hidden_activation!r}")

        if rng is None:
            rng = np.random.default_rng(seed)
        self.rng = rng

        # Initialise network. Scaling by 1/sqrt(fan-in) keeps the
        # pre-activations O(1) whatever the input dimension.
        if self.nhidden > 0:
            self.weights1 = (rng.random((self.nin + 1, self.nhidden)) - 0.5) \
                * 2 / np.sqrt(self.nin)
            self.weights2 = (rng.random((self.nhidden + 1, self.nout)) - 0.5) \
                * 2 / np.sqrt(self.nhidden)
        else:
            # No hidden layer: the "hidden" activations *are* the inputs
            # (bias column included), so weights2 maps nin+1 -> nout.
            self.weights1 = np.zeros((self.nin + 1, 0))
            self.weights2 = (rng.random((self.nin + 1, self.nout)) - 0.5) \
                * 2 / np.sqrt(self.nin)

    # ------------------------------------------------------------------
    # forward pass
    # ------------------------------------------------------------------
    def mlpfwd(self, inputs):
        """Run the network forward. ``inputs`` must carry the -1 bias column."""
        if self.nhidden > 0:
            a = np.dot(inputs, self.weights1)
            if self.hidden_activation == 'sigmoid':
                h = _sigmoid(self.beta * a)
            elif self.hidden_activation == 'tanh':
                h = np.tanh(self.beta * a)
            else:  # 'linear'
                h = self.beta * a
            self.hidden = np.concatenate(
                (h, -np.ones((np.shape(inputs)[0], 1))), axis=1)
        else:
            self.hidden = inputs

        outputs = np.dot(self.hidden, self.weights2)

        if self.outtype == 'linear':
            return outputs
        elif self.outtype == 'logistic':
            return _sigmoid(self.beta * outputs)
        else:  # softmax, computed in a numerically stable way
            z = outputs - np.max(outputs, axis=1, keepdims=True)
            e = np.exp(z)
            return e / np.sum(e, axis=1, keepdims=True)

    # ------------------------------------------------------------------
    # loss and gradients
    # ------------------------------------------------------------------
    def loss(self, inputs, targets):
        """Mean squared error 0.5*sum((o-t)^2)/N. ``inputs`` carries the bias."""
        outputs = self.mlpfwd(inputs)
        ndata = np.shape(inputs)[0]
        return 0.5 * np.sum((outputs - targets) ** 2) / ndata

    def _deltas(self, outputs, targets, ndata):
        """dL/d(output pre-activation), one row per data point."""
        if self.outtype == 'linear':
            return (outputs - targets) / ndata
        elif self.outtype == 'logistic':
            # sigma'(a) = beta * sigma(a) * (1 - sigma(a))
            return self.beta * (outputs - targets) * outputs \
                * (1.0 - outputs) / ndata
        else:
            # Full softmax Jacobian: do_j/da_k = o_j (delta_jk - o_k), so
            # dL/da_k = o_k * [ (o_k - t_k) - sum_j (o_j - t_j) o_j ].
            g = outputs - targets
            return outputs * (g - np.sum(g * outputs, axis=1, keepdims=True)) \
                / ndata

    def gradients(self, inputs, targets):
        """Analytic gradient of ``loss`` w.r.t. (weights1, weights2).

        ``inputs`` must already carry the -1 bias column.
        """
        ndata = np.shape(inputs)[0]
        outputs = self.mlpfwd(inputs)
        deltao = self._deltas(outputs, targets, ndata)

        grad2 = np.dot(np.transpose(self.hidden), deltao)

        if self.nhidden > 0:
            h = self.hidden[:, :-1]
            if self.hidden_activation == 'sigmoid':
                dh = self.beta * h * (1.0 - h)
            elif self.hidden_activation == 'tanh':
                dh = self.beta * (1.0 - h ** 2)
            else:  # 'linear'
                dh = self.beta * np.ones_like(h)
            deltah = dh * np.dot(deltao, np.transpose(self.weights2[:-1, :]))
            grad1 = np.dot(np.transpose(inputs), deltah)
        else:
            grad1 = np.zeros_like(self.weights1)

        return grad1, grad2

    # ------------------------------------------------------------------
    # training
    # ------------------------------------------------------------------
    def mlptrain(self, inputs, targets, eta, niterations, verbose=True):
        """Batch gradient descent with momentum. Returns the loss history."""
        ndata = np.shape(inputs)[0]
        inputs = np.concatenate((inputs, -np.ones((ndata, 1))), axis=1)

        updatew1 = np.zeros(np.shape(self.weights1))
        updatew2 = np.zeros(np.shape(self.weights2))
        history = []

        for n in range(niterations):
            outputs = self.mlpfwd(inputs)
            error = 0.5 * np.sum((outputs - targets) ** 2) / ndata
            history.append(error)
            if verbose and np.mod(n, 500) == 0:
                print(f"    iteration {n:5d}   loss {error:.6f}")

            deltao = self._deltas(outputs, targets, ndata)

            updatew2 = eta * np.dot(np.transpose(self.hidden), deltao) \
                + self.momentum * updatew2

            if self.nhidden > 0:
                h = self.hidden[:, :-1]
                if self.hidden_activation == 'sigmoid':
                    dh = self.beta * h * (1.0 - h)
                elif self.hidden_activation == 'tanh':
                    dh = self.beta * (1.0 - h ** 2)
                else:  # 'linear'
                    dh = self.beta * np.ones_like(h)
                deltah = dh * np.dot(deltao,
                                     np.transpose(self.weights2[:-1, :]))
                updatew1 = eta * np.dot(np.transpose(inputs), deltah) \
                    + self.momentum * updatew1
                self.weights1 -= updatew1

            self.weights2 -= updatew2

        history.append(0.5 * np.sum((self.mlpfwd(inputs) - targets) ** 2) / ndata)
        return history

    def earlystopping(self, inputs, targets, valid, validtargets, eta,
                      niterations=100, verbose=False):
        """Train in bursts, stopping once the validation error stops falling."""
        valid = np.concatenate(
            (valid, -np.ones((np.shape(valid)[0], 1))), axis=1)

        old_val_error1 = 100002
        old_val_error2 = 100001
        new_val_error = 100000

        count = 0
        while ((old_val_error1 - new_val_error) > 0.001) \
                or ((old_val_error2 - old_val_error1) > 0.001):
            count += 1
            self.mlptrain(inputs, targets, eta, niterations, verbose=verbose)
            old_val_error2 = old_val_error1
            old_val_error1 = new_val_error
            validout = self.mlpfwd(valid)
            new_val_error = 0.5 * np.sum((validtargets - validout) ** 2) \
                / np.shape(valid)[0]

        if verbose:
            print("Stopped after", count, "bursts;", new_val_error,
                  old_val_error1, old_val_error2)
        return new_val_error

    # ------------------------------------------------------------------
    # evaluation
    # ------------------------------------------------------------------
    def predict(self, inputs):
        """Forward pass on raw inputs (adds the bias column for you)."""
        inputs = np.concatenate(
            (inputs, -np.ones((np.shape(inputs)[0], 1))), axis=1)
        return self.mlpfwd(inputs)

    def confmat(self, inputs, targets, show=True):
        """Confusion matrix (rows = true class, columns = predicted).

        Returns the accuracy as a fraction in [0, 1].
        """
        outputs = self.predict(inputs)
        nclasses = np.shape(targets)[1]

        if nclasses == 1:
            nclasses = 2
            predicted = np.where(outputs > 0.5, 1, 0).ravel()
            actual = np.asarray(targets).ravel().astype(int)
        else:
            predicted = np.argmax(outputs, 1)
            actual = np.argmax(targets, 1)

        cm = np.zeros((nclasses, nclasses), dtype=int)
        for i in range(nclasses):
            for j in range(nclasses):
                cm[i, j] = np.sum((actual == i) & (predicted == j))

        accuracy = np.trace(cm) / np.sum(cm)
        if show:
            print("Confusion matrix (rows = true class, "
                  "columns = predicted class):")
            print(cm)
            print(f"Percentage correct: {accuracy * 100:.2f}")
        return accuracy
