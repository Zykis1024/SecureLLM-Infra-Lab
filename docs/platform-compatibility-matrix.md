# 平台能力逐项对照

PASS 指下述范围实测通过，PARTIAL 只完成一个子集，FAIL 为实际失败，SKIPPED 主动跳过，UNAVAILABLE 缺前提，UNSUPPORTED 超出支持范围，NOT_TESTED 没有实测。表中 — 表示 NOT_TESTED，× 表示 UNSUPPORTED。

|能力|macOS M5|GitHub Ubuntu|Debian container|Native Linux ARM64|Linux Engine|Windows|
|---|---|---|---|---|---|---|
|Python 3.12|PASS|PASS|PASS|—|—|×|
|uv|PASS|PASS|—|—|—|×|
|Dependency Lock|PASS|PASS|—|—|—|×|
|Default Environment|PASS|PASS|—|—|—|×|
|Enhanced Environment|PASS|PASS|—|—|—|×|
|FastAPI|PASS|PASS|PARTIAL|—|—|×|
|NeMo Guardrails|PASS|PASS|PASS|—|—|×|
|Ruff|PASS|PASS|—|—|—|×|
|Python Compile|PASS|PASS|—|—|—|×|
|Default pytest|PASS|PASS|—|—|—|×|
|Enhanced pytest|PASS|PASS|—|—|—|×|
|Dataset Validation|PASS|PASS|—|—|—|×|
|Evaluation|PASS|PASS|PASS|—|—|×|
|Bash Scripts|PASS|PASS|—|—|—|×|
|GNU Make|PASS|PASS|—|—|—|×|
|Operations CLI|PASS|PASS|—|—|—|×|
|Platform Detection|PASS|PASS|PASS|—|—|×|
|Docker CLI|PASS|PARTIAL|—|—|PARTIAL|×|
|Docker Engine|PASS|PARTIAL|—|—|PARTIAL|×|
|Buildx|PASS|PARTIAL|—|—|PARTIAL|×|
|Docker Build|PASS|—|—|—|—|×|
|Compose|PASS|PARTIAL|—|—|PARTIAL|×|
|Native Gateway|PASS|—|—|—|—|×|
|Hybrid Gateway|PASS|—|—|—|—|×|
|Runtime Policy|PASS|—|—|—|—|×|
|SBOM|PARTIAL|—|—|—|—|×|
|Current Image|PASS|×|—|—|×|×|
|Historical Image|PASS|×|—|—|×|×|
|Cleanup|PASS|—|PASS|—|—|×|

Mac 栏包含由主机编排的 Desktop Linux VM 服务。Debian 栏只统计独立评测容器。Engine 栏为同一 Ubuntu 作业的只读观察。原生 ARM 主机尚无样本，Windows 未列入支持计划。详见[逐项证据](../experiments/phase-4.1/compatibility-matrix.json)和[命令表](makefile-platform-support.md)。
