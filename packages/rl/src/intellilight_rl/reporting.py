"""Real learning curves and paired validation metrics, rendered without a GUI."""
from __future__ import annotations

import csv
import html
import json
from pathlib import Path
from typing import Any

import numpy as np


# ---------------------------------------------------------------------------
# Live real-time chart (cập nhật sau mỗi episode, giống snake-game RL)
# ---------------------------------------------------------------------------

class LiveChart:
    """Cửa sổ matplotlib cập nhật live sau mỗi episode huấn luyện.

    Bố cục 2×2:
      [0] Reward / agent / step qua mỗi episode training
      [1] Xe dừng chờ: training vs DQN validation vs native baseline
      [2] Xe hoàn thành hành trình (arrived)
      [3] Epsilon – tỉ lệ khám phá giảm dần
    """

    def __init__(self, title: str = "IntelliLight — Shared DQN Training") -> None:
        import matplotlib
        # Chọn backend có GUI; nếu không có display thì tự fallback
        for backend in ("TkAgg", "Qt5Agg", "QtAgg", "GTK3Agg"):
            try:
                matplotlib.use(backend)
                import matplotlib.pyplot as plt
                plt.figure()          # test: sẽ raise nếu không có display
                plt.close()
                break
            except Exception:
                continue
        else:
            raise RuntimeError(
                "Không tìm thấy GUI backend cho matplotlib. "
                "Kiểm tra DISPLAY hoặc cài python3-tk / pyqt5."
            )

        import matplotlib.pyplot as plt
        self._plt = plt
        self._fig: Any = None
        self._axes: Any = None
        self._title = title

        # Dữ liệu training (mỗi episode 1 điểm)
        self._ep: list[int] = []
        self._reward: list[float] = []
        self._stopped: list[float] = []
        self._arrived: list[int] = []
        self._epsilon: list[float] = []

        # Dữ liệu validation (mỗi checkpoint 1 điểm)
        self._val_ep: list[int] = []
        self._val_dqn: list[float] = []
        self._val_native: list[float] = []

        self._build()

    # ------------------------------------------------------------------
    def _build(self) -> None:
        plt = self._plt
        plt.ion()
        self._fig, axes = plt.subplots(2, 2, figsize=(13, 8))
        self._fig.suptitle(self._title, fontsize=13, fontweight="bold")
        try:
            self._fig.canvas.manager.set_window_title("IntelliLight Training")
        except Exception:
            pass
        self._axes = axes
        self._fig.tight_layout(rect=[0, 0, 1, 0.94])
        plt.show(block=False)
        self._redraw()
        plt.pause(0.1)

    # ------------------------------------------------------------------
    def update_episode(
        self,
        episode: int,
        mean_reward: float,
        mean_stopped: float,
        arrived: int,
        epsilon: float,
    ) -> None:
        """Gọi sau mỗi training episode."""
        self._ep.append(episode)
        self._reward.append(mean_reward)
        self._stopped.append(mean_stopped)
        self._arrived.append(arrived)
        self._epsilon.append(epsilon)
        self._redraw()

    def update_validation(
        self,
        episode: int,
        dqn_stopped: float,
        native_stopped: float,
    ) -> None:
        """Gọi sau mỗi validation checkpoint."""
        self._val_ep.append(episode)
        self._val_dqn.append(dqn_stopped)
        self._val_native.append(native_stopped)
        self._redraw()

    # ------------------------------------------------------------------
    def _smooth(self, values: list[float], window: int = 5) -> list[float]:
        w = min(window, len(values))
        return [float(np.mean(values[max(0, i - w + 1): i + 1])) for i in range(len(values))]

    def _redraw(self) -> None:
        plt = self._plt
        axs = self._axes.flat

        # ── Panel 0: Reward ───────────────────────────────────────────
        ax = axs[0]
        ax.cla()
        if self._ep:
            ax.plot(self._ep, self._reward, color="#93c5fd", linewidth=1, alpha=0.5, label="Episode")
            ax.plot(self._ep, self._smooth(self._reward), color="#2563eb", linewidth=2, label="Rolling-5 mean")
        ax.set(title="Reward / agent / step  (↑ tốt hơn)",
               xlabel="Episode", ylabel="Reward")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.2)

        # ── Panel 1: Xe dừng ─────────────────────────────────────────
        ax = axs[1]
        ax.cla()
        if self._ep:
            ax.plot(self._ep, self._stopped, color="#fca5a5", linewidth=1, alpha=0.5, label="Training (toàn mạng)")
            ax.plot(self._ep, self._smooth(self._stopped), color="#dc2626", linewidth=1.5, alpha=0.7)
        if self._val_ep:
            ax.plot(self._val_ep, self._val_dqn, "o-", color="#2563eb", linewidth=2, markersize=5, label="DQN (validation)")
            if self._val_native:
                ax.axhline(float(np.mean(self._val_native)), color="#d97706",
                           linestyle="--", linewidth=1.5, label="Native baseline")
        ax.set(title="Xe dừng chờ đèn  (↓ tốt hơn)",
               xlabel="Episode", ylabel="Mean stopped vehicles")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.2)

        # ── Panel 2: Arrived ─────────────────────────────────────────
        ax = axs[2]
        ax.cla()
        if self._ep:
            ax.plot(self._ep, self._arrived, color="#6ee7b7", linewidth=1, alpha=0.5, label="Episode")
            ax.plot(self._ep, self._smooth(self._arrived), color="#059669", linewidth=2, label="Rolling-5 mean")
        ax.set(title="Xe hoàn thành hành trình  (↑ tốt hơn)",
               xlabel="Episode", ylabel="Arrived vehicles")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.2)

        # ── Panel 3: Epsilon ─────────────────────────────────────────
        ax = axs[3]
        ax.cla()
        if self._ep:
            ax.plot(self._ep, self._epsilon, color="#a78bfa", linewidth=2, label="ε (exploration rate)")
            ax.fill_between(self._ep, 0, self._epsilon, alpha=0.12, color="#7c3aed")
        ax.set(title="Epsilon — tỉ lệ khám phá (↓ khi học xong)",
               xlabel="Episode", ylabel="ε", ylim=(-0.02, 1.05))
        ax.legend(fontsize=8)
        ax.grid(alpha=0.2)

        self._fig.tight_layout(rect=[0, 0, 1, 0.94])
        self._fig.canvas.draw()
        self._fig.canvas.flush_events()
        plt.pause(0.02)

    # ------------------------------------------------------------------
    def save(self, path: Path) -> None:
        """Lưu snapshot cuối cùng ra file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fig.savefig(path, dpi=145)

    def close(self) -> None:
        try:
            self._plt.close(self._fig)
        except Exception:
            pass


def rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as stream:
        return list(csv.DictReader(stream))


def render_report(output: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    training, evaluations, native = (rows(output / name) for name in ("episodes.csv", "evaluation.csv", "baseline.csv"))
    if not training and not evaluations:
        return
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), constrained_layout=True)
    ax = axes.flat[0]
    x = [int(r["episode"]) for r in training]
    values = np.array([float(r["mean_reward"]) for r in training])
    ax.plot(x, values, color="#2563eb", alpha=.35, label="Episode reward (mean per agent/step)")
    if len(values):
        smooth = [np.mean(values[max(0, i-4):i+1]) for i in range(len(values))]
        ax.plot(x, smooth, color="#2563eb", label="Rolling mean, up to 5 episodes")
    ax.set(title="Training reward (higher is better)", xlabel="Training episode", ylabel="Reward / agent / decision")
    ax.legend(fontsize=8)
    checkpoints = sorted({int(r["training_episode"]) for r in evaluations})
    for ax, metric, title, ylabel in zip(axes.flat[1:],
            ["mean_stopped", "arrived", "teleport_starts"],
            ["Validation: stopped vehicles (lower is better)", "Validation: completed trips (higher is better)", "Validation: teleport events (lower is better)"],
            ["Mean vehicles stopped in whole network", "Completed trips / episode", "Teleport starts / episode"]):
        if native:
            b = np.array([float(r[metric]) for r in native])
            ax.axhline(b.mean(), color="#d97706", linestyle="--", label="Native actuated baseline")
        if checkpoints:
            grouped = [np.array([float(r[metric]) for r in evaluations if int(r["training_episode"]) == ep]) for ep in checkpoints]
            means = np.array([v.mean() for v in grouped])
            stds = np.array([v.std() for v in grouped])
            ax.plot(checkpoints, means, "o-", color="#2563eb", label="Shared DQN, deterministic")
            ax.fill_between(checkpoints, means - stds, means + stds, alpha=.15, color="#2563eb", label="±1 std across evaluation seeds")
        ax.set(title=title, xlabel="Training episode of checkpoint", ylabel=ylabel)
        ax.legend(fontsize=8)
    for ax in axes.flat:
        ax.grid(alpha=.18)
    fig.suptitle("IntelliLight — one shared DQN for all controllable signals\nTraining and validation are separate; curves are measured, not illustrative", fontsize=13)
    for extension in ("png", "svg"):
        temporary = output / f"learning_curves.tmp.{extension}"
        fig.savefig(temporary, dpi=145)
        temporary.replace(output / f"learning_curves.{extension}")
    plt.close(fig)
    final_path = output / "test_comparison.json"
    best_path = output / "best_validation.json"
    report_path = final_path if final_path.exists() else best_path
    if report_path.exists():
        report = json.loads(report_path.read_text())
        title = "Final held-out SUMO seeds" if final_path.exists() else "Best validation checkpoint"
        rows_html = "".join(f"<tr><td>{html.escape(k)}</td><td>{report['native'][k]}</td><td>{report['dqn'][k]}</td></tr>" for k in report["native"])
        comparison_html = f"<h2>{title}</h2><p>All improvement checks passed: <strong>{report['improved_under_checks']}</strong></p><table><tr><th>Metric</th><th>Native</th><th>DQN</th></tr>{rows_html}</table>"
    else:
        comparison_html = "<p>Validation has not completed.</p>"
    page = f"""<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="30"><title>IntelliLight learning curves</title>
<style>body{{font:16px system-ui;max-width:1200px;margin:30px auto;padding:0 18px;color:#172033;background:#fff}}img{{width:100%}}table{{border-collapse:collapse}}td,th{{padding:8px 14px;border-bottom:1px solid #ddd;text-align:left}}code{{background:#eee;padding:2px 4px}}</style>
<h1>Shared DQN — tiến trình học thực tế</h1><p>{len(training)} episode train hoàn tất. Reward cao hơn là tốt hơn; queue/teleport thấp hơn là tốt hơn. Các checkpoint được đánh giá cùng seed và nhu cầu xe với baseline actuated.</p>
<img src="learning_curves.svg" alt="Training reward and validation stopped vehicles, arrivals and teleports by episode">
{comparison_html}<p>Độ lệch chuẩn qua các seed không phải khoảng tin cậy. Kết quả áp dụng cho bộ route và khoảng thời gian đã chạy; xem xe còn trong mạng và chưa xuất phát khi so sánh.</p>
<p><a href="episodes.csv">Episode CSV</a> · <a href="evaluation.csv">Validation CSV</a> · <a href="baseline.csv">Baseline CSV</a> · <a href="config.json">Cấu hình</a> · <a href="manifest.json">Scenario manifest</a></p></html>"""
    temporary = output / "report.tmp.html"
    temporary.write_text(page)
    temporary.replace(output / "report.html")
