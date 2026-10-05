"""Inspect a saved Shared DQN and predict one signal's action without running SUMO."""
from __future__ import annotations

import argparse
from pathlib import Path


# Illustrative two-phase signal: A is green, B is next, no third phase.
# Groups: [exists, incoming density, incoming queue, outgoing density].
# Tail: [green elapsed / max_green, min_green reached, in clearance].
EXAMPLE_OBSERVATION = [
    1, 0.40, 0.20, 0.60,
    1, 0.70, 0.50, 0.10,
    0, 0, 0, 0,
    0.25, 1, 0,
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Saved Shared DQN .zip")
    parser.add_argument(
        "--observation", type=float, nargs="+", default=EXAMPLE_OBSERVATION,
        help="Normalized observation values; defaults to the illustrative 15-value vector",
    )
    args = parser.parse_args()
    if not args.model.is_file():
        parser.error(f"Không tìm thấy model: {args.model}")

    import numpy as np
    import torch
    from stable_baselines3 import DQN

    torch.set_num_threads(1)
    model = DQN.load(str(args.model), device="cpu")
    signature = getattr(model, "intellilight_signature", {})
    if signature.get("action_version") != "keep-next-native-clearance-v1":
        parser.error("Model này không dùng hành động KEEP/NEXT của Shared DQN")
    if model.action_space.n != 2:
        parser.error("Model phải có đúng 2 hành động KEEP/NEXT")

    observation = np.asarray(args.observation, dtype=np.float32)
    if observation.shape != model.observation_space.shape:
        parser.error(
            f"Model cần input có kích thước {model.observation_space.shape}; "
            f"bạn đã nhập {observation.shape}"
        )
    if not np.isfinite(observation).all() or not model.observation_space.contains(observation):
        parser.error("Các giá trị input phải hữu hạn và nằm trong khoảng [0, 1]")

    action, _ = model.predict(observation, deterministic=True)
    with torch.inference_mode():
        tensor, _ = model.policy.obs_to_tensor(observation)
        q_values = model.policy.q_net(tensor).cpu().numpy()[0]

    print(f"Model: {args.model}")
    print("Input: [" + ", ".join(f"{value:.4g}" for value in observation) + "]")
    print("Mạng neural:")
    print(model.policy.q_net.q_net)
    print(f"Q(0 — giữ pha): {q_values[0]:.6f}")
    print(f"Q(1 — yêu cầu chuyển pha): {q_values[1]:.6f}")
    chosen = int(action.item())
    label = "GIỮ PHA" if chosen == 0 else "YÊU CẦU CHUYỂN SANG PHA KẾ TIẾP"
    print(f"Hành động DQN chọn: {chosen} — {label}")
    print("Đây là dự đoán; runner vẫn kiểm tra điều kiện chuyển pha trước khi thực hiện.")


if __name__ == "__main__":
    main()
