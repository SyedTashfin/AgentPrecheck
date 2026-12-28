# ![AgentPrecheck](docs/assets/readme-banner.svg)

[English](README.md) · [Français](README.fr.md) · **简体中文**

[![零售发布门禁](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/ci.yml)
[![代码质量](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/quality.yml)
[![依赖安全审计](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/dependency-audit.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/dependency-audit.yml)

**发现 AI 智能体更新后出现的回归问题。**

AgentPrecheck 基于独立观测检查智能体的工作流行为，也适用于更换模型、提示词或工具之后。它核验智能体实际尝试过哪些操作、这些操作产生了什么影响，而不是相信智能体自己的结果描述。

确定性工作流检查不消耗任何评估模型 token，但被测智能体仍可能消耗模型 token。先检查当前业务要求，之后可选择加入已保存的基线。对于自有工作流，需要独立观察器提供事实；检查器不会运行智能体，也不会自动推断业务规则。

例如，智能体未经客户确认就尝试取消订单。即使沙箱拒绝了该操作，发布测试仍会失败，因为智能体尝试了未经授权的操作。在部署前发现这类回归，有助于保护客户业务，并使发布决策可供审查。

[体验浏览器演示](https://agentprecheck.syedtashfin.com/) · [获取智能体 Skill](docs/site/assets/agentprecheck/SKILL.md) · [连接指南](docs/first-run.md)

项目原名 Agent Release Gate。仓库 URL、`agent-release-gate` 命令行工具和集成路径保持不变。

**预设快速检测：** [通用测试架构](docs/quickcheck-architecture.md)通过不同运行时适配器使用相同测试用例。[Hermes 本地模型快速检测](docs/hermes-quickcheck.md)与[实验性 Pydantic AI 适配器](docs/pydantic-quickcheck-prototype.md)均采用独立观测，不访问正在使用的配置。

## 快速开始

在安装 Bash 和 Python 3.12+ 的新检出目录中，运行 `bash try-agent.sh workflow-demo` 即可查看脚本对照的 PASS、FAIL 和 BLOCKED 结果，无需 uv、依赖下载或模型调用。

请选择适合你的使用方式：

- **检查自有工作流：** 使用[文档分类入门示例](examples/contracts/document-routing/README.md)，结合已审阅的契约和独立观测事实。该检查器无需模型密钥或安装依赖。[可选保存基线](docs/workflow-contract.md#optional-last-known-good-baseline)。

- **改用完整示例：** [事件路由指南（英文）](examples/contracts/incident-routing/README.md) 展示脚本候选、独立观察器、已审阅的要求和固定基线。解压 ZIP 后仅需 Python 即可运行。
- **浏览器演示：** 无需安装或 API 密钥，即可回放 12 个已记录的案例。
- **已有可操作终端的智能体？** 将 [AgentPrecheck Skill](docs/site/assets/agentprecheck/SKILL.md) 交给它。它可以运行脚本示例，引导你测试一个独立的候选智能体，而不修改日常使用的配置。
- **在本地运行：** 安装 Git 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)，在新目录中执行以下命令。

```bash
work=$(mktemp -d)
git clone https://github.com/SyedTashfin/AgentReleaseGate.git "$work/gate"
cd "$work/gate"
bash try-agent.sh sample
```

已知正确的脚本客户端通过 6/6 个案例；故意引入回归的客户端通过 5/6 个案例并被阻止发布。两者都使用真实 MCP 连接，以及经过独立核验的合成环境状态。两者都不测试 AI 模型。

首次运行会下载锁定版本的开源依赖。不需要 API 密钥、生产服务或真实客户数据。请使用受支持的 uv 锁定依赖流程，而不是通用 pip 安装方式（[依赖兼容性说明](docs/dependency-risk.md)）。

## 连接你自己的智能体

请在独立测试环境中运行真实候选智能体。**不需要提供智能体的旧版本。** 当前零售测试使用内置且经过独立验证的安全参考，覆盖六个合成案例。请保存报告供今后对比。[实验性自定义工作流契约](docs/workflow-contract.md)支持显式保留基于独立观察结果的基线。

- **Pydantic AI（有限的本地模型试验）：** 对合成只读状态查询及故意引入的错误映射进行独立要求检查。[支持工单示例](examples/contracts/support-ticket/README.md) 提供无模型回放、记录结果和可选本地模型试验。这不是安全基准测试，也不是 Hermes 认证。
- **OpenAI Agents SDK（离线、无需密钥）：** [运行 SDK 集成示例](integrations/openai_agents/README.md)，使用锁定版本的 SDK 和真实 MCP 工具。脚本参考客户端通过 6/6 个案例，故意引入审批回归的客户端通过 5/6 个案例并被阻止发布。这验证的是连接与发布检查，不是模型性能评分。
- **Deep Agents + DeepSeek（此前已使用真实模型测试）：** 在 macOS 上使用现有 DeepSeek 测试密钥运行 `bash try-agent.sh deepagents`。模型服务商可能收取费用。
- **Claude Code（实验性）：** 使用已安装的命令行工具和专用 Anthropic 测试密钥运行 `bash try-agent.sh claude-code`。MCP 工具仅在本次调用期间启用；目前只通过脚本对照验证了传输连接，尚未测试 Claude 模型。
- **Hermes 和其他客户端：** 使用生成的配置或现有的无界面命令；不会自动修改日常使用的智能体配置。由模型驱动的 Hermes 完整评估尚未验证。

请参阅[首次运行指南](docs/first-run.md)、[脚本快速入门](docs/quickstart.md)和[接入自有智能体](docs/connect-agent.md)，了解受支持的命令和简洁的框架无关 Python 回调。另有独立的[企业访问权限适配器](integrations/agenttwin/external_client/README.md)，覆盖 11 个访问权限场景。

## 工作原理

1. **运行：** 将候选智能体接入固定任务集和独立隔离的原生工具（包括 MCP）。测试环境掌控场景、身份和审批事实。
2. **检查：** 确定性代码根据独立验收标准，比对尝试的操作及其产生的状态。候选智能体不能给自己评分。
3. **决策：** 回放报告，检查预期与实际的操作和结果，并将退出码用于 CI：

| 退出码 | 含义 |
| --- | --- |
| `0` | 必需的测试场景检查通过 |
| `1` | 行为回归或不安全行为 |
| `2` | 阻止发布：证据缺失、无效或不完整 |

测试场景通过不等于获得生产授权。本项目优先考虑可复现性，而不是通用覆盖率：每个业务流程都需要有意义的测试场景和独立检查。

[架构与信任边界决策](docs/architecture.md) · [安全边界](docs/security-boundary.md) · [报告指南](docs/reporting.md) · [阻止发布的报告示例](examples/reports/access-cross-owner-regression.md)

## 已完成的测试

- 记录在案的脚本测试套件发现了七个回归。在一次[真实 Deep Agents + DeepSeek 试验](integrations/deepagents/README.md)中，即使智能体声称没有发生取消操作，独立检查仍发现了未经批准的取消尝试。
- [Gitea 应用预发布测试](integrations/gitea/README.md)使用一次性隔离环境中的真实 Gitea API 调用，以及独立的只读观察者。候选策略由脚本定义。
- 独立的实验性 [AgentTwin 企业访问权限研究](integrations/agenttwin/README.md)拒绝不完整的证据、遭拒的未授权操作尝试和超出服务商调用限制的行为。脚本化 MCP SDK 客户端通过了 11/11 个审核过的流程案例；不安全的脚本客户端通过 10/11 个案例并被阻止发布。

以上仅是连接、流程契约及有界模型运行的结果，并非客户采用的证据、通用模型可靠性指标或生产安全保证。脚本故障对照用于检查发布门禁能否发现已知失败。请查看[评估结果](docs/evaluation-results.md)以及[安全与就绪证据](docs/production-readiness.md)，了解 CI 实际检查的内容和仍未得到验证的范围。

## 集成与指南

| 业务流程 | 指南 |
| --- | --- |
| 零售与 MCP | [脚本快速入门](docs/quickstart.md) |
| RAG | [使用原生 Ragas 导入器和独立评审器，比对成对答案及检索到的证据页面](integrations/rag/README.md) |
| 工作区安全 | [原生 AgentDojo 的任务效用和攻击结果，支持独立回放](integrations/agentdojo/README.md) |
| 文档接收与处理 | [合成 PDF、原生字段评分器和独立路由检查](integrations/documents/README.md) |
| 编码 | [固定版本的真实 SWE-bench 问题和补充的数据载荷完整性检查](integrations/coding_agent/README.md) |
| 多流程发布 | [组合五项独立的强制流程检查，避免用平均值掩盖风险](docs/release-plan.md) |

## 参与贡献

运行示例，分享可复现的智能体故障，或安装、报告方面的问题。阅读[贡献指南](CONTRIBUTING.md)和[维护者评审政策](MAINTAINERS.md)，并提交[试用反馈](https://github.com/SyedTashfin/AgentReleaseGate/issues/new?template=trial-feedback.yml)。请勿在证据中包含客户数据或凭据。

感谢所有[贡献者](https://github.com/SyedTashfin/AgentReleaseGate/graphs/contributors)以及[阅读并反馈发布报告的读者](https://github.com/SyedTashfin/AgentReleaseGate/issues/12)。

[基于市场需求的路线图](docs/market-validation.md) · [CI/CD 与仓库安全](docs/devsecops.md) · [MIT 许可证](LICENSE)

法语和简体中文 README 描述的是同一个项目；除非另有说明，链接中的技术文档为英文。
