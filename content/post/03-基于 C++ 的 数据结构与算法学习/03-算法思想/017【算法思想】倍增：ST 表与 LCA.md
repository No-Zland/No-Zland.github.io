---
title: 017【算法思想】倍增：ST 表与 LCA
tags:
  - 算法思维
  - 阶段四
  - 算法/图论/树
created: 2026-11-27
updated: 2026-11-27
---

# 【算法思想】倍增

> 把「向上走 $d$ 步」按二进制拆成 $\log n$ 次跳跃，用 $\log$ 的代价换掉 $O(d)$ 的暴力。

## 定义
倍增预处理 $fa[k][u]$ 表示 $u$ 的 $2^k$ 级祖先：$d$ 的第 $k$ 位是 1 就跳 $2^k$ 级。同一思想落在静态数组上就是 ST 表，$st[k][i]$ 表示从 $i$ 起长 $2^k$ 的区间最值，两块拼出任意区间。

**识别信号**：多次问「$u,v$ 的最近公共祖先」「路径上的最大边」「$u$ 的第 $k$ 个祖先」→ 倍增 LCA；静态数组、只查不改的区间最值 → ST 表；$n\le 5\times10^5$ 且多次查路径 → 倍增 LCA 或树链剖分。只查一次且 $n$ 很小，BFS 记父亲就够。

## 模板
```cpp
const int N = 500005, LOG = 19;                  // 2^LOG >= n；n=5e5 取 19
int dep[N], fa[LOG + 1][N];  vector<int> g[N];
void dfs(int u, int p) {
    fa[0][u] = p, dep[u] = dep[p] + 1;           // dep[0]=0、fa[k][0]=0 作哨兵
    for (int k = 1; k <= LOG; ++k) fa[k][u] = fa[k - 1][fa[k - 1][u]];
    for (int v : g[u]) if (v != p) dfs(v, u);
}
int lca(int u, int v) {
    if (dep[u] < dep[v]) swap(u, v);
    for (int k = 0, d = dep[u] - dep[v]; k <= LOG; ++k) if (d >> k & 1) u = fa[k][u];
    if (u == v) return u;
    for (int k = LOG; k >= 0; --k) if (fa[k][u] != fa[k][v]) { u = fa[k][u]; v = fa[k][v]; }
    return fa[0][u];                             // 停在 LCA 的两个儿子
}

for (int i = 1; i <= n; ++i) st[0][i] = a[i];   // ST 表：O(n log n) 建表、O(1) 查询区间最值
for (int k = 1; (1 << k) <= n; ++k) for (int i = 1; i + (1 << k) - 1 <= n; ++i)
    st[k][i] = max(st[k - 1][i], st[k - 1][i + (1 << k - 1)]);
int k = __lg(r - l + 1), ans = max(st[k][l], st[k][r - (1 << k) + 1]);
```

## 例题
P3379 模板 LCA：$q$ 次询问 $u,v$ 的最近公共祖先，预处理 $O(n\log n)$，单次 $O(\log n)$，空间 $O(n\log n)$。手推 7 点树（$1$ 连 $2,3$，$2$ 连 $4,5$，$3$ 连 $6,7$）：$lca(4,6)=1$。

## 易错
- `LOG` 取小了：$n=2\times10^5$ 还写 17，最高的点跳不到根
- `dep[0]` 不是 0、根的父亲没设 0，倍增读到脏值
- 不先跳深度差就同步跳，深的点越过 LCA，答案变成 LCA 的祖先
- 同步跳从低位开始，容易越过 LCA；必须高位优先
- ST 表查询第二块起点写成 `l + (1<<k)`，应为 `r - (1<<k) + 1`

## 真题
- [x] [树到云端](https://ac.nowcoder.com/acm/problem/293975) · 牛客
- [ ] [小红的树上路径查询（easy）](https://ac.nowcoder.com/acm/problem/281354) · 牛客
- [ ] [【模板】最近公共祖先（LCA）](https://www.luogu.com.cn/problem/P3379) · 洛谷

## 下一步
→ [007【数据结构】树：直径与树上差分](<017【数据结构】树：直径与树上差分.md>)：LCA 拿来量路径距离
→ [008【数据结构】高级树结构：线段树与树状数组](<018【数据结构】高级树结构：线段树与树状数组.md>)：树链剖分把路径拆成 dfn 区间后要配线段树
