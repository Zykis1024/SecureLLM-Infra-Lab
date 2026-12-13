# Phase 4.2 · Python CI 实验档案

2026-12-13，Asia/Shanghai。记录中的时间采用 UTC。基线 84b090295865928dddc9b9c71ef4e9f786c924e9，工具 819e2ccee5e5383d51edd746d9937ad0b85f8c6e，树 47deb8085f70098456d31d2a09d339ab3420bc4d。原始命令为 make -s 加 op，ms 是整个进程墙钟时间。每批次开始时刻见 created_at。检查 code 是项目内部状态，raw_exit 如有记录则来自底层命令，exit 是 Make 结果。子集与总集不可累加。

- [本机结果](local-validation.json) 来自已有双环境。 [新克隆](fresh-clone-validation.json) 来自本地 git clone --no-local --single-branch，独立中文空格路径，开始时没有 .env、虚拟环境、artifacts 或 .uv-cache。仍可能共享预装工具和主机缓存。第一次 setup-all 已有默认环境，第二次是重复同步。
- [远端作业](github-actions-validation.json) 的第一条是最初工具提交，第二条是修正编译检查后的正式工具提交。每次按 GitHub API 与日志中 CI_RECORD 核对临时检出、树、作业名、运行号和尝试次数。表内 offset 包含依赖等待，workflow_s 按开始至更新时间估算，不能与作业求和或账单混为一谈。下载和排队未独立计量。
- [故障传播](failure-propagation.json) 在同一工具提交的隔离副本修改临时输入，每次还原后核对工作树。断言夹具还命中了 lint。跳过、取消与回执错配是本机调用工作流汇总脚本的模拟输入。远端正常运行未故意制造失败。
- [评测](evaluation-validation.json) 只保存合成数据的聚合结论。SDK 事件是走过的检测阶段数。旧报告与新评测分别核验。实际时长与平台见命令和作业文件。
- 代码、归档和文档独立提交。最终 PR 及 main 的检查在归档后发生，见 [PR #17](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/17) 和本地主线回执。未修改历史实验。
