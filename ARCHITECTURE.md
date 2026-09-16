# Intelligent Traffic Signal Control Platform
## Big Data + Cloud Computing + Reinforcement Learning

> **Project scope:** Build a cloud-native traffic control platform using **SUMO** as a digital twin/data generator, **Kafka** for event streaming, **Spark Structured Streaming** for distributed feature processing, **Reinforcement Learning** for adaptive traffic-signal control, and **Kubernetes** for deployment/scaling.

---

## 1. Project Goal

The system is designed to demonstrate **both Big Data and Cloud Computing** through a realistic intelligent-traffic use case.

The core closed loop is:

```text
SUMO
  ↓
TraCI Collector
  ↓
Kafka
  ↓
Spark Structured Streaming
  ↓
Traffic Features
  ↓
RL Controller
  ↓
Signal Command
  ↓
SUMO Traffic Light Controller
```

The platform should support:

- real-time traffic-event ingestion;
- distributed stream processing;
- historical data storage;
- RL-based traffic-light control;
- multiple controller baselines for comparison;
- distributed SUMO simulation workers;
- monitoring and dashboards;
- Docker/Kubernetes deployment;
- horizontal scalability experiments.

---

## 2. High-Level Architecture

```mermaid
flowchart LR
    SUMO["SUMO Simulation / Digital Twin"]
    COLLECTOR["TraCI Data Collector"]
    KAFKA["Kafka Event Bus"]
    SPARK["Spark Structured Streaming"]
    PG["PostgreSQL"]
    MINIO["MinIO / S3 Data Lake"]
    RL["RL Controller<br/>FixedTime / MaxPressure / DQN / PressLight"]
    ACTUATOR["SUMO Signal Actuator"]
    MLFLOW["MLflow Model Registry"]
    API["FastAPI"]
    UI["React Dashboard"]
    PROM["Prometheus"]
    GRAF["Grafana"]

    SUMO -->|"vehicle / lane / signal state"| COLLECTOR
    COLLECTOR -->|"traffic.raw / signal.status"| KAFKA
    KAFKA -->|"traffic.raw"| SPARK
    SPARK -->|"traffic.feature"| KAFKA
    SPARK -->|"analytics"| PG
    SPARK -->|"Parquet batches"| MINIO
    KAFKA -->|"traffic.feature"| RL
    RL -->|"signal.command / rl.metrics"| KAFKA
    KAFKA -->|"signal.command"| ACTUATOR
    ACTUATOR -->|"TraCI setPhase()"| SUMO
    MINIO -->|"historical data"| RL
    RL -->|"trained models"| MLFLOW
    MLFLOW -->|"production model"| RL
    PG --> API
    KAFKA --> API
    API --> UI
    API --> PROM
    SPARK --> PROM
    KAFKA --> PROM
    RL --> PROM
    PROM --> GRAF
```

---

## 3. Core Architecture Principles

### 3.1 SUMO is the Digital Twin

For version 1, **SUMO is the main source of traffic data**.

SUMO provides exact simulation data through TraCI:

- vehicle position;
- speed;
- waiting time;
- lane ID;
- queue/halting count;
- vehicle count;
- current traffic-light phase;
- simulation step;
- arrivals/departures.

Later, a real-world adapter may replace SUMO:

```text
Simulation:
SUMO → SUMO Adapter → TrafficState

Real world:
Camera → YOLO → Tracking → Camera Adapter → TrafficState
```

Everything after `TrafficState` should remain unchanged.

### 3.2 Kafka Carries Events, Not Large Binary Data

Kafka should transport event data such as:

- traffic measurements;
- aggregated features;
- signal states;
- RL actions;
- RL metrics;
- system metrics.

If image/video support is added later:

```text
Video / Frames → MinIO / S3
Kafka → metadata + object URI only
```

### 3.3 Spark is the Big Data Processing Layer

Spark Structured Streaming is responsible for:

- consuming high-volume traffic events;
- time-window aggregation;
- feature engineering;
- regional/global traffic analytics;
- storing historical data;
- generating RL-ready state representations.

Example:

```text
traffic.raw
     ↓
Spark 5-second window
     ↓
vehicle_count
queue_length
mean_speed
pressure
     ↓
traffic.feature
```

### 3.4 RL Must Not Depend Directly on SUMO

RL consumes a stable `TrafficFeature` interface. This keeps the ML component independent from the simulator.

---

## 4. End-to-End Data Flow

```mermaid
sequenceDiagram
    participant S as SUMO
    participant C as TraCI Collector
    participant K as Kafka
    participant SP as Spark
    participant R as RL Controller
    participant A as Signal Actuator

    S->>C: lane / vehicle / signal state
    C->>K: traffic.raw
    SP->>K: consume traffic.raw
    SP->>K: produce traffic.feature
    R->>K: consume traffic.feature
    R->>K: produce signal.command
    A->>K: consume signal.command
    A->>S: traci.trafficlight.setPhase()
```

Historical/training flow:

```mermaid
flowchart LR
    K["Kafka"] --> S["Spark"]
    S --> D["MinIO / S3 Data Lake"]
    D --> B["Spark Batch"]
    B --> T["RL Training"]
    T --> M["MLflow"]
    M --> I["RL Inference Service"]
```

---

## 5. Kafka Topics

| Topic | Producer | Consumer | Purpose |
|---|---|---|---|
| `traffic.raw` | SUMO Collector | Spark | Raw lane/intersection events |
| `traffic.feature` | Spark | RL, API | Aggregated RL-ready state |
| `signal.status` | SUMO Collector | Spark, API | Current traffic-light phase |
| `signal.command` | RL | SUMO Actuator | Requested next traffic phase |
| `rl.metrics` | RL | API, Storage | Reward, loss, episode metrics |
| `system.metrics` | Services | Monitoring | Application/system metrics |

Use `intersection_id` as Kafka partition key to preserve ordering per intersection and enable parallel processing.

---

## 6. Event Contracts

### 6.1 `traffic.raw`

```json
{
  "schema_version": "1.0",
  "simulation_id": "sim-001",
  "timestamp": 120,
  "intersection_id": "J01",
  "lane_id": "J01_N_0",
  "vehicle_count": 17,
  "halting_count": 11,
  "mean_speed": 4.7,
  "current_phase": 2
}
```

### 6.2 `traffic.feature`

```json
{
  "schema_version": "1.0",
  "simulation_id": "sim-001",
  "timestamp": 120,
  "intersection_id": "J01",
  "queue": {
    "north": 12,
    "south": 5,
    "east": 21,
    "west": 7
  },
  "mean_speed": 6.4,
  "pressure": -11.2,
  "current_phase": 2
}
```

### 6.3 `signal.command`

```json
{
  "schema_version": "1.0",
  "simulation_id": "sim-001",
  "timestamp": 120,
  "intersection_id": "J01",
  "next_phase": 3,
  "controller": "presslight",
  "model_version": "v1"
}
```

### 6.4 `rl.metrics`

```json
{
  "schema_version": "1.0",
  "simulation_id": "sim-001",
  "episode": 15,
  "step": 120,
  "intersection_id": "J01",
  "reward": -18.4,
  "loss": 0.031,
  "epsilon": 0.12,
  "controller": "dqn"
}
```

---

## 7. Spark Processing

Suggested flow:

```text
traffic.raw
    ↓
parse schema
    ↓
watermark
    ↓
groupBy(intersection_id, time window)
    ↓
aggregate
    ↓
derive features
    ↓
traffic.feature
```

Suggested windows:

```text
1 second  → near-real-time display
5 seconds → RL state
1 minute  → dashboard statistics
5 minutes → regional analytics
```

---

## 8. Data Lake Design

Store historical data in **Parquet**.

```text
traffic/
├── raw/
│   └── date=YYYY-MM-DD/
│       └── simulation_id=sim-001/
│           └── part-*.parquet
├── features/
│   └── date=YYYY-MM-DD/
│       └── simulation_id=sim-001/
│           └── part-*.parquet
├── rl/
│   └── date=YYYY-MM-DD/
│       └── controller=presslight/
│           └── part-*.parquet
└── models/
```

---

## 9. Reinforcement Learning Layer

Implement in this order:

```text
FixedTime
   ↓
MaxPressure
   ↓
DQN
   ↓
PressLight
```

Optional: `CoLight`.

Use a common interface:

```python
class Controller:
    def predict(self, state: TrafficState) -> SignalAction:
        ...
```

---

## 10. Training vs Inference

Training:

```text
Historical Parquet
      ↓
Training Pipeline
      ↓
PyTorch
      ↓
MLflow
```

Inference:

```text
traffic.feature
      ↓
RL Inference Service
      ↓
signal.command
```

The online inference path must not perform full model training.

---

## 11. SUMO Scaling Strategy

The system should support many simulation workers:

```text
Simulation Manager
        │
        ├── SUMO Worker 1
        ├── SUMO Worker 2
        ├── SUMO Worker 3
        ├── ...
        └── SUMO Worker N
```

Example workload:

```text
100 SUMO workers
× 100 intersections
× 1 event/intersection/second
=
10,000 events/second
```

Benchmark:

- events/second;
- Kafka throughput;
- Kafka consumer lag;
- Spark processing latency;
- Spark batch duration;
- CPU;
- RAM;
- storage throughput.

---

## 12. Cloud Deployment

First deploy with Docker Compose, then Kubernetes.

```mermaid
flowchart TB
    subgraph K8S["Kubernetes Cluster"]
        SIM["SUMO Workers"]
        K["Kafka"]
        SP["Spark Workers"]
        RL["RL Service"]
        API["FastAPI"]
        FE["React"]
        PG["PostgreSQL"]
        OBJ["MinIO"]
        PROM["Prometheus"]
        GRAF["Grafana"]
    end

    SIM --> K
    K --> SP
    SP --> K
    K --> RL
    RL --> K
    API --> PG
    API --> K
    FE --> API
    SP --> OBJ
    PROM --> GRAF
```

Cloud concepts demonstrated:

- containerization;
- orchestration;
- service discovery;
- horizontal scaling;
- load balancing;
- fault recovery;
- distributed processing;
- distributed storage;
- observability;
- CI/CD.

---

## 13. Monitoring

Prometheus should collect:

**Kafka**
- producer throughput;
- consumer lag;
- partition count;
- broker health.

**Spark**
- processing latency;
- input rows/sec;
- processed rows/sec;
- failed batches;
- executor CPU/RAM.

**RL**
- inference latency;
- episode reward;
- training loss;
- model version.

**SUMO**
- active simulations;
- simulated vehicles;
- simulation speed;
- completed episodes.

**API**
- request rate;
- p95 latency;
- error rate.

Grafana should visualize these metrics.

---

## 14. Web Dashboard

Recommended pages:

### Live Traffic
- current simulation;
- active vehicles;
- average speed;
- average waiting time;
- queue length;
- current signal phase;
- latest RL decision.

### Experiments
Compare:
- FixedTime;
- MaxPressure;
- DQN;
- PressLight.

Metrics:
- average waiting time;
- average travel time;
- throughput;
- queue length;
- RL reward.

### Infrastructure
- Kafka events/sec;
- Kafka lag;
- Spark latency;
- active SUMO workers;
- CPU/RAM;
- Kubernetes replicas.

---

## 15. Team Ownership — 6 Members

| Member | Primary Responsibility | Deliverables |
|---|---|---|
| Member 1 | SUMO / Simulation | network, routes, TraCI collector, signal actuator, parallel simulation |
| Member 2 | Kafka / Event Contracts | Kafka cluster, topics, producers/consumers, schemas |
| Member 3 | Big Data | Spark Streaming, Spark Batch, MinIO, PostgreSQL, feature engineering |
| Member 4 | RL / ML | FixedTime, MaxPressure, DQN, PressLight, MLflow |
| Member 5 | Backend + Frontend | FastAPI, WebSocket, React dashboard, experiment APIs |
| Member 6 | Cloud / DevOps / Integration | Docker, Kubernetes, CI/CD, Prometheus, Grafana |

Dependency map:

```mermaid
flowchart LR
    M1["Member 1<br/>SUMO"]
    M2["Member 2<br/>Kafka"]
    M3["Member 3<br/>Spark / Data"]
    M4["Member 4<br/>RL"]
    M5["Member 5<br/>API / UI"]
    M6["Member 6<br/>Cloud / Integration"]

    M1 -->|"traffic.raw"| M2
    M2 --> M3
    M3 -->|"traffic.feature"| M4
    M4 -->|"signal.command"| M2
    M2 --> M1
    M3 --> M5
    M4 --> M5
    M1 --> M6
    M2 --> M6
    M3 --> M6
    M4 --> M6
    M5 --> M6
```

---

## 16. Repository Structure

```text
intelligent-traffic-platform/
│
├── contracts/
│   ├── traffic_raw.json
│   ├── traffic_feature.json
│   ├── signal_command.json
│   ├── rl_metrics.json
│   └── README.md
├── simulation/
│   ├── sumo/
│   │   ├── networks/
│   │   ├── routes/
│   │   └── configs/
│   ├── collector/
│   ├── actuator/
│   └── load-generator/
├── streaming/
│   ├── kafka/
│   ├── producer/
│   ├── consumer/
│   └── schemas/
├── bigdata/
│   ├── streaming/
│   ├── batch/
│   ├── feature-engineering/
│   └── sql/
├── rl/
│   ├── fixed_time/
│   ├── max_pressure/
│   ├── dqn/
│   ├── presslight/
│   ├── training/
│   └── inference/
├── backend/
│   └── fastapi/
├── frontend/
│   └── react/
├── infra/
│   ├── docker/
│   ├── kubernetes/
│   ├── monitoring/
│   └── ci/
├── storage/
│   ├── postgres/
│   └── minio/
├── tests/
│   ├── integration/
│   ├── contract/
│   └── performance/
├── docker-compose.yml
└── README.md
```

---

## 17. Git Workflow

```text
main
└── develop
    ├── feat/sumo
    ├── feat/kafka
    ├── feat/spark
    ├── feat/rl
    ├── feat/dashboard
    └── feat/cloud
```

Flow:

```text
feature branch
      ↓
Pull Request
      ↓
CI
      ↓
develop
      ↓
integration test
      ↓
main
```

Every PR should pass:
- lint;
- unit tests;
- contract validation;
- Docker build.

---

## 18. Development Strategy

Do not wait for another member to finish.

Each module starts with mock data:

- Member 1: `SUMO → print traffic.raw`
- Member 2: `fake producer → Kafka → fake consumer`
- Member 3: `fake traffic.raw → Spark → traffic.feature`
- Member 4: `fake traffic.feature → controller → signal.command`
- Member 5: `mock API → dashboard`
- Member 6: `Docker Compose skeleton`

---

## 19. Milestones

### Milestone 1 — Infrastructure Skeleton
Docker Compose + Kafka + PostgreSQL + MinIO + FastAPI.

### Milestone 2 — SUMO Data Pipeline
`SUMO → TraCI → traffic.raw → Kafka`

### Milestone 3 — Big Data Pipeline
`Kafka → Spark → traffic.feature → PostgreSQL / MinIO`

### Milestone 4 — Closed Loop with FixedTime
`SUMO → Kafka → Spark → FixedTime → signal.command → SUMO`

### Milestone 5 — MaxPressure
Replace FixedTime with MaxPressure and compare traffic metrics.

### Milestone 6 — DQN / PressLight
Train and deploy RL controller.

### Milestone 7 — Dashboard
Show traffic, RL, and infrastructure metrics.

### Milestone 8 — Kubernetes
Scale SUMO workers and Spark workers; measure throughput and latency.

---

## 20. Required Experiments

### Traffic-control experiments
Compare:
- average waiting time;
- average travel time;
- queue length;
- throughput.

Controllers:
- FixedTime;
- MaxPressure;
- DQN;
- PressLight.

### Big Data experiments
Vary:
- events/sec;
- Kafka partitions;
- Spark workers;
- SUMO workers.

Measure:
- throughput;
- latency;
- consumer lag;
- processing time.

### Cloud experiments
Vary Kubernetes replicas.

Measure:
- CPU;
- RAM;
- p95 API latency;
- pod recovery;
- horizontal-scaling behavior.

---

## 21. Definition of Done

The project is complete when this works end-to-end:

```text
Start Experiment
      ↓
SUMO workers start
      ↓
Traffic events enter Kafka
      ↓
Spark generates traffic features
      ↓
RL generates signal decisions
      ↓
SUMO traffic lights change
      ↓
Data is stored
      ↓
Dashboard updates
```

Example experiment:

```json
{
  "scenario": "grid-4x4",
  "controller": "presslight",
  "simulations": 10,
  "duration": 3600
}
```

---

## 22. Version 1 vs Future Extension

### Version 1
Use:
- SUMO;
- Kafka;
- Spark;
- MinIO;
- PostgreSQL;
- RL;
- FastAPI;
- React;
- Docker;
- Kubernetes;
- Prometheus;
- Grafana.

No real camera processing is required.

### Future Real-World Extension

```text
Camera
  ↓
YOLO
  ↓
ByteTrack
  ↓
TrafficState Adapter
```

Then publish the same traffic-state contract so the rest of the platform remains unchanged.

---

## 23. Team Rules

1. **Do not change event schemas independently.**
2. `contracts/` is the source of truth.
3. Every service must run independently.
4. Every service must provide a Dockerfile.
5. Services communicate only through documented APIs/topics.
6. RL must not depend directly on SUMO internals.
7. Spark owns feature engineering.
8. Member 6 owns integration, not all infrastructure work.
9. Each member writes tests for their module.
10. `main` must always represent a demonstrable version.

---

## 24. Architecture Reference

Figma / FigJam board:

https://www.figma.com/board/9PflITkEtPhd96kDXHhdbo

---

## Final Summary

> **A cloud-native Big Data streaming platform for intelligent traffic-signal control. SUMO acts as the digital twin, Kafka handles real-time events, Spark processes large-scale traffic streams, RL generates adaptive signal decisions, and Kubernetes provides scalable cloud deployment.**

The AI component is important, but the **distributed streaming, storage, scalability, deployment, and observability** are equally important because the project must satisfy both **Big Data** and **Cloud Computing** requirements.
