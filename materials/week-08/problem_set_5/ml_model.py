"""Thin Keras wrappers used by Problem Set 5.

`DNN` builds a fully connected feed-forward network, `RNN` replaces the
first layer with an LSTM. Both take a `Data` object (see `data.py`) and
read the input / output shapes off it.

Design notes that matter for the exercises:

* The optimizer is chosen from `{'sgd', 'rms_prop', 'adam'}` and all three
  are reachable -- Exercise 2 asks you to compare them.
* A softmax output is trained with **categorical** cross-entropy. Binary
  cross-entropy on a 10-way softmax is a different (and much flatter)
  objective; it trains, which is exactly what makes the mistake hard to
  see.
* R^2 is *not* a Keras metric here. A metric is averaged over mini-batches,
  and the denominator of R^2 (the variance of the target) is computed
  inside each batch. For a slowly varying series a batch of 256 consecutive
  minutes has almost no variance, so the per-batch R^2 is a ratio of two
  small numbers and means nothing. `r_squared()` below computes it once,
  globally, after `predict`.
* Keras 3 idioms throughout: an explicit `Input` layer, `model.fit`
  history collected into a DataFrame with `pd.DataFrame(history.history)`.
"""

import numpy as np
import pandas as pd
import tensorflow as tf
from matplotlib import pyplot as plt
from sklearn.metrics import confusion_matrix

OPTIMIZERS = ("sgd", "rms_prop", "adam")


def r_squared(y_true, y_pred):
    """Global (not per-batch) coefficient of determination."""
    y_true = np.asarray(y_true, dtype=float).ravel()
    y_pred = np.asarray(y_pred, dtype=float).ravel()
    ss_res = np.sum((y_true - y_pred) ** 2)
    ss_tot = np.sum((y_true - y_true.mean()) ** 2)
    return float(1.0 - ss_res / ss_tot)


def make_optimizer(opti, learning_rate):
    assert opti in OPTIMIZERS, f"invalid optimizer, choose among {list(OPTIMIZERS)}"
    if opti == "sgd":
        return tf.keras.optimizers.SGD(learning_rate=learning_rate)
    if opti == "rms_prop":
        return tf.keras.optimizers.RMSprop(learning_rate=learning_rate)
    return tf.keras.optimizers.Adam(learning_rate=learning_rate)


class DNN:
    """Feed-forward network for regression (1 output) or classification."""

    def __init__(self):
        self.model = None
        self.hist_training = None

    # -- construction ---------------------------------------------------
    def create_model(
        self,
        data,
        learning_rate=0.005,
        opti="adam",
        batch_normalization=False,
        activation="relu",
        architecture=(64, 32, 16),
        drop_out=0.0,
        verbose=0,
    ):
        architecture = list(architecture)
        assert all(isinstance(u, (int, np.integer)) for u in architecture), (
            "architecture must be a list of integers, one per hidden layer"
        )
        optimizer = make_optimizer(opti, learning_rate)

        output_dim = data.y_tr.shape[1]
        model = self._create_network(
            data, architecture, batch_normalization, activation, drop_out
        )

        if output_dim == 1:
            # regression: mean absolute error, with mse reported alongside
            model.compile(loss="mae", optimizer=optimizer, metrics=["mae", "mse"])
        else:
            # classification: the output is a softmax over `output_dim`
            # classes and the targets are one-hot, so the matching loss is
            # categorical cross-entropy.
            model.compile(
                loss=tf.keras.losses.CategoricalCrossentropy(from_logits=False),
                optimizer=optimizer,
                metrics=["accuracy"],
            )
        if verbose:
            model.summary()
        self.model = model
        return self

    def _hidden_stack(self, architecture, batch_normalization, activation, drop_out):
        layers = []
        for units in architecture:
            layers.append(tf.keras.layers.Dense(units, activation=activation))
            if drop_out > 0.0:
                layers.append(tf.keras.layers.Dropout(rate=drop_out, seed=12345))
            if batch_normalization:
                layers.append(tf.keras.layers.BatchNormalization())
        return layers

    def _output_layer(self, output_dim):
        if output_dim == 1:
            return tf.keras.layers.Dense(1)
        return tf.keras.layers.Dense(output_dim, activation="softmax")

    def _create_network(self, data, architecture, batch_normalization, activation, drop_out):
        input_dim = data.X_tr.shape[1]
        output_dim = data.y_tr.shape[1]
        layers = [tf.keras.layers.Input(shape=(input_dim,))]
        layers += self._hidden_stack(
            architecture, batch_normalization, activation, drop_out
        )
        layers.append(self._output_layer(output_dim))
        return tf.keras.Sequential(layers)

    # -- training -------------------------------------------------------
    def train_model(self, data, epoch=10, bs=256, verbose=0, seed=1234):
        tf.keras.utils.set_random_seed(seed)
        history = self.model.fit(
            x=data.X_tr,
            y=data.y_tr,
            batch_size=bs,
            epochs=epoch,
            validation_data=(data.X_va, data.y_va),
            verbose=verbose,
        )
        self.hist_training = pd.DataFrame(history.history)
        return self.hist_training

    def predict(self, X, verbose=0):
        return self.model.predict(X, verbose=verbose)

    # -- reporting ------------------------------------------------------
    def plot_history(self, label_):
        self.hist_training[["loss", "val_loss"]].plot()
        plt.grid(True)
        plt.xlabel("epochs")
        plt.ylabel("loss")
        plt.title(label_)
        plt.show()

    def show_performance(self, label_, data):
        """Learning curve plus an out-of-sample summary."""
        self.plot_history(label_)
        output_dim = data.y_te.shape[1]
        pred = self.predict(data.X_te)

        if output_dim == 1:
            print("=" * 56)
            print("Out-of-sample performance")
            print(f"  MAE : {np.mean(np.abs(data.y_te - pred)):.6f}")
            print(f"  MSE : {np.mean((data.y_te - pred) ** 2):.6f}")
            print(f"  R^2 : {r_squared(data.y_te, pred):.6f}   (computed globally)")
            print("=" * 56)
            return pred

        cf = confusion_matrix(
            y_true=np.argmax(data.y_te, 1), y_pred=np.argmax(pred, 1)
        )
        acc = np.trace(cf) / cf.sum()
        frame = pd.DataFrame(
            cf,
            index=[f"True {i}" for i in range(cf.shape[0])],
            columns=[f"Pred {i}" for i in range(cf.shape[1])],
        )
        print(frame)
        print(f"\ntest accuracy: {acc:.4f}")
        return pred


class RNN(DNN):
    """Same interface, but the first layer is an LSTM over a lag window."""

    def _create_network(self, data, architecture, batch_normalization, activation, drop_out):
        output_dim = data.y_tr.shape[1]
        layers = [tf.keras.layers.Input(shape=(data.X_tr.shape[1], data.X_tr.shape[2]))]
        for i, units in enumerate(architecture):
            if i == 0:
                layers.append(tf.keras.layers.LSTM(units))
            else:
                layers.append(tf.keras.layers.Dense(units, activation=activation))
            if drop_out > 0.0:
                layers.append(tf.keras.layers.Dropout(rate=drop_out, seed=12345))
            if batch_normalization:
                layers.append(tf.keras.layers.BatchNormalization())
        layers.append(self._output_layer(output_dim))
        return tf.keras.Sequential(layers)
