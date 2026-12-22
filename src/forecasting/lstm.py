"""A single LSTM trained across all products, forecasting all 60 days at once."""

import numpy as np
import torch
from torch import nn

from src.forecasting.features import FeatureBuilder
from src.forecasting.panel import HORIZON

INPUT_DAYS = 56


class DemandLSTM(nn.Module):
    def __init__(self, n_dept: int, n_store: int, hidden: int = 48):
        super().__init__()
        self.lstm = nn.LSTM(5, hidden, batch_first=True)
        self.dept = nn.Embedding(n_dept, 4)
        self.store = nn.Embedding(n_store, 4)
        self.head = nn.Sequential(nn.Linear(hidden + 8 + 6, 48), nn.ReLU(), nn.Linear(48, 1))

    def forward(self, past, future, dept, store):
        _, (state, _) = self.lstm(past)
        context = torch.cat([state[-1], self.dept(dept), self.store(store)], dim=1)
        context = context[:, None].expand(-1, HORIZON, -1)
        return nn.functional.softplus(self.head(torch.cat([context, future], dim=2))[..., 0])


def _covariates(builder: FeatureBuilder, rows: np.ndarray, days: np.ndarray) -> np.ndarray:
    angle = 2 * np.pi * builder.panel.calendar["day_of_week"].to_numpy()[days] / 7
    shared = np.stack([np.sin(angle), np.cos(angle), builder.events[days]], axis=1)
    shared = np.repeat(shared[None], len(rows), axis=0)
    return np.concatenate([shared, builder.snap[np.ix_(rows, days)][..., None]], axis=2)


def _batch(builder: FeatureBuilder, rows: np.ndarray, origin: int):
    past_days = np.arange(origin - INPUT_DAYS + 1, origin + 1)
    future_days = np.arange(origin + 1, origin + HORIZON + 1)
    scale = builder.panel.sales[rows, origin - 90 : origin + 1].mean(axis=1) + 0.25
    past_sales = builder.panel.sales[np.ix_(rows, past_days)] / scale[:, None]
    past = np.concatenate([past_sales[..., None], _covariates(builder, rows, past_days)], axis=2)
    price = (
        builder.panel.price[np.ix_(rows, future_days)] / builder.panel.price[rows, origin][:, None]
    )
    ahead = np.repeat(np.arange(1, HORIZON + 1)[None] / HORIZON, len(rows), axis=0)
    future = np.concatenate(
        [_covariates(builder, rows, future_days), price[..., None] - 1, ahead[..., None]], axis=2
    )
    codes = (torch.from_numpy(c[rows].astype("int64")) for c in (builder.dept, builder.store))
    tensors = (torch.from_numpy(a.astype("float32")) for a in (past, future))
    return (*tensors, *codes), scale


def fit_lstm(builder: FeatureBuilder, cutoff: int, seed: int, steps: int = 500) -> DemandLSTM:
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = DemandLSTM(int(builder.dept.max()) + 1, int(builder.store.max()) + 1)
    optimizer = torch.optim.Adam(model.parameters(), lr=3e-3)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, steps)
    origins = cutoff - HORIZON - 7 * np.arange(0, 44)
    for _ in range(steps):
        origin = int(rng.choice(origins))
        launched = np.flatnonzero(builder.launched(origin))
        rows = rng.choice(launched, min(512, len(launched)), replace=False)
        inputs, scale = _batch(builder, rows, origin)
        actual = builder.panel.sales[rows, origin + 1 : origin + HORIZON + 1] / scale[:, None]
        loss = nn.functional.mse_loss(model(*inputs), torch.from_numpy(actual))
        optimizer.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        schedule.step()
    return model.eval()


def predict_lstm(model: DemandLSTM, builder: FeatureBuilder, cutoff: int) -> np.ndarray:
    forecast = np.zeros((len(builder.dept), HORIZON), dtype="float32")
    for rows in np.array_split(np.flatnonzero(builder.launched(cutoff)), 16):
        inputs, scale = _batch(builder, rows, cutoff)
        with torch.no_grad():
            forecast[rows] = model(*inputs).numpy() * scale[:, None]
    return forecast
