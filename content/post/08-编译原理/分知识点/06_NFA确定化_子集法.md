---
created: 2026-12-29 17:48
---
# 06 NFA 确定化：子集法

## 1. 两个基本运算

- $\varepsilon\text{-}Closure(I)$：从 $I$ 中任一状态经任意条 $\varepsilon$ 边能到达的全部状态。
- $I_a=\varepsilon\text{-}Closure(\{t\mid \exists s\in I,\ s\xrightarrow{a}t\})$：$I$ 读 $a$ 后到达状态集，再取 $\varepsilon$-闭包。

## 2. 算法步骤

1. 求 $\varepsilon\text{-}Closure(\{S_0\})$ 作为 DFA 初态。
2. 对每个状态集 $I$、每个输入 $a$ 求 $I_a$；新集合登记为新 DFA 状态。
3. 含 NFA 终态的集合为 DFA 终态。
4. 直到不再产生新集合，重命名并画转换图。

![子集法：带 ε 边的 NFA 确定化为 DFA](https://aka.doubaocdn.com/l/DUKLvwKHcd)

## 3. 因果链

- ∵ NFA 一个状态读一个字符可能到达多个状态，且可能先经 $\varepsilon$ 边跳转 ∴ 确定化时不能只取单个后继，而要把"所有可能到达的状态"组成一个集合。
- ∵ 对状态集求 $\varepsilon$-闭包等价于"在不读字符的情况下还能到达哪些状态" ∴ 每读一个字符后必须先闭包，再作为 DFA 的一个状态。
- ∵ 每个 DFA 状态是一个 NFA 状态集合，且每个字符只有唯一后继集合 ∴ 得到的 DFA 无分叉，可直接模拟。

## 4. 易错点

- 闭包要反复迭代，直到不再有新状态加入（$\varepsilon$ 边可串联）。
- 只有"集合中包含 NFA 终态"时，该 DFA 状态才是终态。
- 若某状态集对某字符没有任何后继，该转移为空（可作为死状态或直接报错）。
