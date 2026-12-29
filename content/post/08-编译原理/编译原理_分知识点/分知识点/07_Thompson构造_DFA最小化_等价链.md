---
created: 2026-12-29 21:24
---
# 07 Thompson 构造、DFA 最小化与等价链

## 1. Thompson 法：正规式 → NFA

对基本构件分别用固定的"子 NFA + $\varepsilon$ 边"拼装：

- $\varepsilon$：一条 $\varepsilon$ 边连接初态、终态。
- $a$：初态经 $a$ 到终态。
- 并 $s\mid t$：新初态经 $\varepsilon$ 分别进入 $N(s),N(t)$，二者终态经 $\varepsilon$ 汇到新终态。
- 连接 $st$：$N(s)$ 终态经 $\varepsilon$ 连到 $N(t)$ 初态。
- 闭包 $s^*$：加两条 $\varepsilon$ 边形成回路，并允许跳过 $N(s)$。

![Thompson 构造：正规式与 NFA 的对应规则](https://aka.doubaocdn.com/l/ronCpdYHBC)

## 2. DFA 最小化（分割法）

状态等价条件：

1. 一致性：同为终态或同为非终态。
2. 蔓延性：对所有输入符号，转移到等价状态。

算法：

1. 初始分 $\{$终态$\}$、$\{$非终态$\}$。
2. 反复按"各输入符号转移去向所在分组"细分。
3. 直到不可再分；每组选一个代表，删除其余状态并改写边。

- ∵ 两个状态若对所有输入都转移到等价状态、且终态性相同，则它们识别的语言完全一致 ∴ 可合并，得到状态数最少的 DFA。

## 3. 等价链（必背）

$$\text{正规式}\ \Longleftrightarrow\ \text{NFA}\ \Longleftrightarrow\ \text{DFA}\ \Longleftrightarrow\ \text{正规文法（3 型）}$$

- 右线性文法 $A\to aB$ 对应 $A\xrightarrow{a}B$；$A\to a$ 对应 $A\xrightarrow{a}T$（新增终态 $T$）。
- ∵ 正规式、正规文法、有限自动机描述的是同一类正则语言 ∴ 可在三者间互相转换。

## 4. 转换总流程

$$\text{正规式}\xrightarrow{\text{Thompson}}\text{NFA}\xrightarrow{\text{子集法}}\text{DFA}\xrightarrow{\text{分割法}}\text{最小 DFA}$$
