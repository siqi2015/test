# tests — 纯函数单元测试

**不依赖网络与裁判 API**，毫秒级跑完。与 `smoke_test.py`（HTTP 级冒烟，需服务在跑）互补。

## 运行

```powershell
cd "C:\eval-system"
.\.venv\Scripts\python.exe -X utf8 run_tests.py
```

标准库 `unittest`，无需 pytest（内网 PyPI 镜像当前不可达）。

## 覆盖（39 项）

### `test_score_v11.py`（15 项）

| 类 | 测什么 | 对应的真实缺陷 |
| --- | --- | --- |
| `TestFormula` | 全满分、门控、D1 不门控、正确静默 12、漏 must 0、高阶全 0、加权 D、正文不计分 | 公式是否与设计文档 §7 一致 |
| `TestRobustness` | per_card greeting、缺失 greeting、缺维度、空 judge | **`Fraction(float)` TypeError**（曾崩） |
| `TestReportHelpers` | `auto_analysis` 吃 v11 per_card（外层 greeting=null）、v7 结构、空 dict | **遇 None 崩溃**（曾 500） |

### `test_security.py`（24 项）

| 类 | 测什么 |
| --- | --- |
| `TestSafeResultPath` | `..` 穿越、绝对路径、空/NULL、同前缀目录混淆（`results_evil`）、合法子目录 |
| `TestServerBinding` | 只绑 `127.0.0.1`，不得 `0.0.0.0` |
| `TestHttpTraversal` | 两个接口实际返回 400；不存在返回 404 而非 500。**服务没起时自动跳过**，不会启动或干扰服务 |
| `TestUploadHardeningConfig` | `MAX_CONTENT_LENGTH` 已设且 ≥128MB（按历史最大合法上传留余量）；`debug=False` |
| `TestSafeUploadName` | 净化函数：剥路径/控制字符/Windows 保留字符与设备名/首尾点空格、限长 120、**保留中文**、空值兜底 |
| `TestUploadWiring` | `_CSV_TAG` 与 `_PROMPT_OVERRIDE_NAME` 两处上传均接净化；报告 HTML 的 tag 经 `esc_html` |
| `TestUploadLimitBehavior` | Flask test client 本进程验证：超限 413、上传名净化（不碰运行中的服务，测后复位） |
| `TestHttpUploadHardening` | 真实 HTTP 上传穿越文件名返回净化名，测后 reset-prompt。**服务没起自动跳过** |

## 🔴 已修复的真实漏洞（2026-12-16）

`/api/load-jsonl` 与 `/api/generate-report` 直接把查询参数拼到 `OUTPUT_DIR`：

```python
fpath = os.path.join(OUTPUT_DIR, fname)   # 旧代码，无校验
```

`os.path.join` 遇绝对路径会**丢弃基目录**，也不拦 `..`。

**实测证据**：`file=..\README.md` 返回 **500**（文件被打开、JSON 解析失败），
而不存在的文件返回 404 —— 500 证明文件确实被读取了。

**修复**：新增 `safe_result_path()`，用 `realpath` 归一后校验是否仍在 `OUTPUT_DIR` 内，
越界返回 400。修复后实测：穿越全 400、不存在 404、正常文件 200。

## ✅ 已处理的安全项（2026-12-17 三项加固）

| 项 | 处理 | 说明 |
| --- | --- | --- |
| `debug=True` | **已关** | Werkzeug 调试器攻击面与热重载拆明细（E8）机制一并消除；改代码后需手动重启 |
| 上传大小 | **256MB 上限** | 按历史最大合法上传取约 3 倍余量；超限 Flask 自动 413 |
| 上传文件名 | **`safe_upload_name()`** | 不用 werkzeug `secure_filename`（只留 ASCII 会剥没中文 Prompt 名）；自写净化保留 Unicode |

验证：39/39 单元测试 + 9/9 冒烟（含真实裁判调用）。

## 关键期望值的出处

- **正确静默 = 12**：设计 §7.3 原文「无推荐时 n=0，S2=S3=0，保留 S1…正确静默（S1=4）总分 12」
  → S = 200/400 = 0.5 → 24×0.5 = 12。**不是 S 全满分**（那会得 24）。
- **漏任一 must = 0**：同节 S1=0 的情形。
- **D1=0 不门控**：设计 §2.3，D1 是固定占位。
- `item_score` 显示值经 `_disp` 取两位小数，断言用 `places=2`。

写测试时我一度把这两处期望写错（S 全设 4、精度用 4 位），**核对设计文档原文后修正**——
期望值也要有出处，不能凭印象。
