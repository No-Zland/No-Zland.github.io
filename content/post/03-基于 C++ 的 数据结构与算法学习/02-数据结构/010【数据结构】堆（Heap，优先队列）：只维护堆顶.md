---
title: 010【数据结构 · 线性结构】堆（Heap，优先队列）：只维护堆顶
tags:
  - 算法思维
  - 阶段三
created: 2026-11-27
updated: 2026-11-27
---

# 【数据结构 · 线性结构】堆（Heap，优先队列）

> 满足偏序的完全二叉树，只保证堆顶是极值，其余无序。

## 定义

小根堆 $h_i\le h_{2i},h_{2i+1}$，故 $h_1=\min$；兄弟无序，所以堆不能二分、不能查第 $k$ 小。

增删 $O(\log n)$，取顶 $O(1)$，建堆 $O(n)$。

识别信号：随时取极值、合并、第 $k$ 大、数据流中位数、Dijkstra 松弛。

## 模板

```cpp
priority_queue<int> big;                                  // 大根（默认）
priority_queue<int, vector<int>, greater<int>> small;     // 小根
```

对顶堆求中位数：`lo` 存较小一半（大根），`hi` 存较大一半（小根），size 差保持 $\le1$。

```cpp
void add(int x) {
    if (lo.empty() || x <= lo.top()) lo.push(x); else hi.push(x);
    if (lo.size() > hi.size() + 1) { hi.push(lo.top()); lo.pop(); }
    if (hi.size() > lo.size())     { lo.push(hi.top()); hi.pop(); }
}
```

## 易错

- 默认是**大根**，要小根必须写 `greater<int>`
- 堆不能删任意元素：懒删除或换 `multiset`
- 对顶堆 size 差超过 1 → 取中位数越界
- `top()` 前不判空
- 懒删除时没存编号，无法判断是否失效

## 真题

- [x] [求序列的中位数](https://ac.nowcoder.com/acm/problem/282461)
- [ ] [P3378 堆](https://www.luogu.com.cn/problem/P3378)
- [ ] [P1090 合并果子](https://www.luogu.com.cn/problem/P1090)

## 下一步

→ [004【数据结构 · 线性结构】二叉搜索树（BST）：利用有序性加速查找](<011【数据结构】二叉搜索树（BST）：利用有序性加速查找.md>)
