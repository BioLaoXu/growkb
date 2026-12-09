# 分簇峰中心信号热图：computeMatrix 计算与分组绘制方法

> 沉淀自 20260907_SP20260810013（合同 926080706901，ATAC 时序项目，任务卡 `projects/2026/SP20260810013/20261204_atac-timeseries/`）；OXM 封装函数语义均经源码核实（lazyLoad rdb，2026-12-04）。

## 适用场景

时序聚类（kmeans 等）得到分簇的 peak 坐标后，展示每个 cluster 内各条件的 ATAC/bigWig 信号在峰中心 ±1.5kb 的密度热图与均值曲线——即"每个峰簇一个小面板、每行一个峰、横轴是基因组位置"的图。

## 核心洞见：分组是"写进矩阵"的

deepTools 矩阵头自带两层结构，plotHeatmap / plotProfile 的分面板绘制完全由它们驱动：

- `group_boundaries`：**行分组**（哪些峰属于哪个簇，画图时纵向分块）；
- `sample_boundaries`：**列分组**（哪些列属于哪个条件，profile 曲线每条线/横向面板）。

所以"如何分组绘制"的问题，本质是"往矩阵里写入什么行分组/列分组"。有三层正统入口：

### 1. computeMatrix 阶段定组（源头）

- **列组**：bw 传入顺序 + `--samplesLabel` 决定；一个 bw = 一个列组（注意：**每个重复各传一个 bw 时，重复会被当成独立列组**，这是本项目变体的根源，见下文）。
- **行组**：一个 region 文件 = 一个行组（BED/GTF 均可）。想按 cluster 分行组，正统做法是**每个 cluster 一个 region 文件分别算矩阵再 rbind**；或算完一张总矩阵后用 `computeMatrixOperations subset` 按 group 切。

### 2. profileplyr 阶段重分组（最灵活，按外部注释重划）

- `OXM:::groupBy_cus(object, anno_grl=<GRangesList>, include_nonoverlapping=F, group_order=...)`：用一组 GRanges（如按 cluster split 出的 `C1 (n=123)` 列表）与矩阵行取交集，把行重新划进 dpGroup。`include_nonoverlapping=F` 默认只保留有交集的峰；`levels=names(grl)` 决定簇顺序；`group_order` 可再排序/子集。
- **行分组与列分组相互独立**：行按簇重划后，列仍是条件，两维正交。
- `OXM::MatrixOperations(matrixFile, samples=<命名向量>, ...)`：列子集裁剪与重命名（键=旧名、值=新名），不改变"列组"语义本身。

### 3. 画图阶段控制（只影响呈现，不动分组）

- heatmap：`plotHeatmap --colorMap/--colorList`、`--missingDataColor white`；
- profile：`plotProfile --perGroup`（每个行组一条均值曲线）、`--colors` 由 OXM `get_cols(n=样本数)` 自动分配；
- 色标统一：走 `MatrixOperations` 的 `zmin/zmax` 参数写入矩阵，而非画图参数——对应"同一簇内统一色标"的需求。

## OXM 函数链速查（已核源码）

| 步骤 | 函数 | 作用 | 关键参数/语义 |
|---|---|---|---|
| 算矩阵 | `OXM::deeptools_computeMatrix(bw_lst, region_file, npart, extraParams, run=T)` | 包装 computeMatrix | **npart 分片是按行数均分（bfile_split1），与 cluster 无关**，只是并行手段；分片名 `<组名>.<i>.mat.gz`；bw_lst 必须 named（名字=列组标签）；grouplabel 非 "genes" 时自动 relabel |
| 合并 | `computeMatrixOperations rbind` | 纵向拼分片矩阵 | 封装内部自动执行 |
| 读回 | `OXM:::import_deepToolsMat_cus(con)` | .mat.gz → profileplyr 对象 | sample_labels/group_boundaries 来自矩阵头 JSON；NA→0；region 坐标进 GRanges |
| 行重分组 | `OXM:::groupBy_cus(object, anno_grl)` | GRangesList 交集 → 新 dpGroup | 见上；这是"按 cluster 分组绘制"的核心 |
| 列裁剪 | `OXM::MatrixOperations(samples=, zmin=, zmax=)` | 列子集/重命名/锁色标 | samples 是命名向量；samples 全不在矩阵内会 exit |
| 出图 | `OXM:::deeptools_plot(matrixFile, outpath, outFileName, run=T)` | plotHeatmap + plotProfile 双图 | profileplyr 对象自动 export 回写 .gz 再喂 deeptools 子进程；heatmap.color 支持 colormap 名或逗号分隔 colorList |

## 实例变体（本项目，非范式，慎抄）

本项目 `Analysis/v20261204/Analysis.R` 末段的做法：**24 个重复级 bw 全部传入**（每个重复=独立列组）→ `sampleData$Group = sub("..$","",$sample_labels)` 去重复尾号 → `aggregate_profileplyr(obj,"Group",OXM:::matrixs_calc,"mean")` 按条件均值聚合 → 再 groupBy_cus 分簇 → deeptools_plot。

这一步成立的前提**恰好**是本项目样本命名 = `<条件>_<重复>` 且主名即条件前缀（`KO_0h_1` → `KO_0h`）；换个命名约定这行就失效。更常规的替代：① 传入前先做条件级信号（bigWigMerge/平均值），或 ② 列组直接就是条件、重复只留 QC 用。相关 pitfall 已入 `.kb/memory/`。

## 坑点清单

1. `npart>1` 时分片 bed（`cluster_1..8.csv`）在 run=T 后**自动删除**——目录里只剩原 region 文件是正常现象，别当数据丢失；`Computematrix.sh/Rbind.sh` 之类命令存档里引用的分片路径不可直接复跑，需重跑封装重新生成。
2. `--skipZeros --missingDataAsZero`：全零行被跳过、缺失当 0——会影响"峰数对不上 cluster 表行数"的对账预期。
3. plotProfile 曲线颜色由 `get_cols(n=)` 自动分配，**OXM get_cols 失败会直接 exit 进程**（ATAC_V3 MatrixVis.R 因此刻意不调用它，颜色走 CLI 参数）。
4. import 读回时 GTF 来源矩阵会按 transcript 首位置对强制取 min/max（本项目 BED 无此问题）；`group_boundaries[2]` 若与行数不符会被自动重置。

## 可复用入口

- ATAC_V3 管线 `script/R/MatrixVis.R`：纯 R 版（compute_enrichment / groupBy_cus / deeptools_plot_proplyr，免 deeptools 子进程），同一分组思路，含防御式分层与哨兵图，正式管线优先复用它。
- deepTools 裸命令复现：`computeMatrix reference-point --referencePoint center -a 1500 -b 1500 -R <cluster.bed> -S <bws>` + `computeMatrixOperations rbind` + `plotHeatmap/plotProfile`。

## 参考锚点

- 实测项目：`/data/Report/atac_project_2026/20260907_SP20260810013/Analysis/v20261204/`（Analysis.R 484-523 行 + Computematrix.sh + Rbind.sh + Result/3.TimeSeries/signal_heatmap.*）
- 客户需求原文：附件《李玉琳售后11.25 分析要求》（computeMatrix reference-point center -b/-a 1500 + plotHeatmap，同一簇内统一色标）
