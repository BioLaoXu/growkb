# common.R — .kb 共享 R 基础设施（零业务术语：无领域词汇、无 config 读取、无固定数据布局）
#
# 依赖：先 source 同目录 env.R。
# 入库条件：跨脚本 plumbing 且不含业务语义；业务专属辅助留在拥有它的脚本内。

# 致命错误：统一前缀 [script-error]，退出码 1（8.6.1 / 8.6.6）
fail <- function(...) {
  stop("[script-error] ", paste0(...), call. = FALSE)
}

# 可降级告警：统一前缀 [script-warn]，继续执行（8.6.2）
warn_continue <- function(...) {
  message("[script-warn] ", paste0(...))
}

# 输入文件存在且非空校验（8.6.1）
require_file <- function(path, label = "input") {
  if (missing(path) || is.null(path) || !nzchar(path)) {
    fail(label, " file not specified")
  }
  if (!file.exists(path)) {
    fail(label, " file not found: ", path)
  }
  invisible(path)
}

# 文件存在、大小 > 0 且首行非空（8.6.5 空输入分诊）
is_nonempty_file <- function(path) {
  if (!file.exists(path)) return(FALSE)
  info <- file.info(path)
  if (is.na(info$size) || info$size <= 0) return(FALSE)
  first <- tryCatch(readLines(path, warn = FALSE, n = 1), error = function(e) character(0))
  length(first) > 0 && nzchar(trimws(first))
}

# 列级校验：读入表后立即调用，缺列 fail-fast（8.9.4，列出缺失列 + 全部可用列 + 修法）
require_column <- function(df, cols, label = "table") {
  if (is.null(df) || ncol(df) == 0) fail(label, " has no columns")
  missing <- setdiff(cols, colnames(df))
  if (length(missing) > 0) {
    fail(label, " missing required column(s): ", paste(missing, collapse = ", "),
         " | available: ", paste(colnames(df), collapse = ", "),
         " | fix: pass explicit column-name arguments")
  }
  invisible(df)
}

# 统一表格出口：UTF-8 + 制表符 .txt，禁散写 write.csv/fwrite（8.10.2）
save_table <- function(x, filename, outpath = ".",
                       row_names = FALSE, quote = FALSE, na = "NA") {
  if (!dir.exists(outpath)) dir.create(outpath, recursive = TRUE, showWarnings = FALSE)
  dest <- file.path(outpath, paste0(filename, ".txt"))
  utils::write.table(x, file = dest, sep = "\t", quote = quote, row.names = row_names,
                     col.names = if (row_names) NA else TRUE,
                     na = na, fileEncoding = "UTF-8")
  invisible(dest)
}

# 合法空结果哨兵：写出带表头占位表 + *.skip.txt（8.6.5，禁 touch 空产物）
write_skip_sentinel <- function(headers, out_txt, skip_txt, outpath = ".") {
  if (!dir.exists(outpath)) dir.create(outpath, recursive = TRUE, showWarnings = FALSE)
  utils::write.table(setNames(data.frame(matrix(nrow = 0, ncol = length(headers))), headers),
                     file = file.path(outpath, out_txt), sep = "\t", row.names = FALSE,
                     quote = FALSE, fileEncoding = "UTF-8")
  writeLines(paste0("skipped: ", skip_txt), file.path(outpath, sub("\\.txt$", ".skip.txt", out_txt)))
  invisible(file.path(outpath, out_txt))
}
