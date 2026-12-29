---
title: 012【数据结构】Trie（字典树）：公共前缀共享路径
tags:
  - 算法思维
  - 阶段三
created: 2026-11-27
updated: 2026-11-27
---

# 【数据结构】Trie（字典树）

> 把一堆串的公共前缀只存一次，按字符走树。

## 定义

节点上的 `cnt[u]` 记「经过该节点的串数」，恰好等于「以该节点代表的前缀出现了几次」。

识别信号：多串最长公共前缀、前缀出现次数、按字典序排序、与 $x$ 异或最大的数（0-1 Trie）。

## 模板

```cpp
const int MAXNODE = 100005;        // 上界 = 所有串总长 + 1
int trie[MAXNODE][26], cnt[MAXNODE], tot = 0;

void insert(const string& s) {
    int u = 0;
    for (char ch : s) {
        int c = ch - 'a';
        if (!trie[u][c]) trie[u][c] = ++tot;
        u = trie[u][c];
        ++cnt[u];
    }
}
int queryPrefix(const string& s) {
    int u = 0;
    for (char ch : s) {
        int c = ch - 'a';
        if (!trie[u][c]) return 0;
        u = trie[u][c];
    }
    return cnt[u];
}
```

0-1 Trie：把字符换成二进制位，从高到低插；查询时每位优先走与 $x$ 相反的儿子。

## 例题

前缀计数：`insert` 时给沿途节点 `++cnt`，`query` 走到底读 `cnt`。$O(\text{串长})$。

0-1 Trie 求最大异或：第 $b$ 位贡献 $2^b$ 大于所有低位之和，所以「能相反就相反」是全局最优。$O(31)$。

## 易错

- 节点数组按「串数」开，多串共享前缀时 `tot` 超界
- 查询走不通时忘了立即返回 0
- 字符集大小写 / 数字没映射好
- 0-1 Trie 从低位往高位插，贪心失效
- $10^6$ 节点 × 26 个 `int` 约 100MB，超限改 `map` 或链式儿子

## 真题

- [ ] [P8306 字典树](https://www.luogu.com.cn/problem/P8306)
- [ ] [P2580 于是他错误的点名开始了](https://www.luogu.com.cn/problem/P2580)

## 下一步

→ [008【数据结构】高级树结构：线段树与树状数组](<018【数据结构】高级树结构：线段树与树状数组.md>)
