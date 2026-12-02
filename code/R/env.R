# env.R — .kb 共享 R 环境单源（全库唯一允许出现 .libPaths() 的文件）
#
# 用法（业务脚本头部，同目录相对寻址，禁绝对路径）：
#   source(file.path(dirname(this.path()), "env.R"))
#   source(file.path(dirname(this.path()), "common.R"))   # 需要共享工具函数时
#
# 库路径如需扩展，用 KB_R_LIB 环境变量注入，不在此写死机器路径。

.local_lib <- Sys.getenv("KB_R_LIB", unset = "")
if (nzchar(.local_lib) && dir.exists(.local_lib)) {
  .libPaths(c(.local_lib, .libPaths()))
}
rm(.local_lib)
