---
created: 2026-12-29 21:24
updated: 2026-12-30 05:18
---
# 【编译原理】FIRST、FOLLOW、SELECT 计算

## 1. FIRST($\alpha$)

$$FIRST(\alpha)=\{a\mid \alpha\stackrel{*}{\Rightarrow}a\cdots,\ a\in V_T\}$$

若 $\alpha\stackrel{*}{\Rightarrow}\varepsilon$，则 $\varepsilon\in FIRST(\alpha)$。

含义：串 $\alpha$ 能推导出的**第一个终结符**集合；能推空则含 $\varepsilon$。

### 计算规则（对文法符号 $X$）

1. $X$ 是终结符：$FIRST(X)=\{X\}$。
2. $X\to a\cdots$（$a$ 终结符）：$a\in FIRST(X)$。
3. $X\to\varepsilon$：$\varepsilon\in FIRST(X)$。
4. $X\to Y\cdots$：把 $FIRST(Y)$ 中 **所有非 $\varepsilon$ 元素加入** $FIRST(X)$。
5. $X\to Y_1Y_2\cdots Y_k$：依次处理；若 $Y_1,\dots,Y_{i-1}$ 都能推 $\varepsilon$，则把 $FIRST(Y_i)$ 的非 $\varepsilon$ 加入；若全部能推 $\varepsilon$，则 $\varepsilon\in FIRST(X)$。

从左往右扫描产生式右部；前面的符号全部能推出 $\varepsilon$，才允许越过它们，继续取后面符号的 FIRST。

对串 $\alpha=X_1\cdots X_n$：从左到右累加各 $FIRST(X_i)$ 的非 $\varepsilon$；只有前面的符号都能推 $\varepsilon$ 才继续向后；全部可推 $\varepsilon$ 时才加入 $\varepsilon$。

## 2. FOLLOW($A$)

$$FOLLOW(A)=\{a\mid S\stackrel{*}{\Rightarrow}\cdots Aa\cdots,\ a\in V_T\}$$

含义：句型中紧跟在 **非终结符 $A$ 后面**可能出现的**终结符**；结束符 $\#$ 计入开始符号的 FOLLOW。

### 计算规则

1. $\#\in FOLLOW(S)$（$S$ 为开始符号）。
2. 若 $A\to\alpha B\beta$：把 $FIRST(\beta)-\{\varepsilon\}$ （减去空集）加入 $FOLLOW(B)$。
3. 若 $A\to\alpha B$：把 $FOLLOW(A)$ 全部加入 $FOLLOW(B)$。
4. **反复迭代**直到集合不再变化。

- ∵ 当某产生式可推出 $\varepsilon$ 时，当前输入若属于 $FOLLOW(A)$，说明 $A$ 后面应出现该符号 ∴ 此时可用 $A\to\varepsilon$ 展开/归约。

## 3. SELECT($A\to\alpha$)

$$SELECT(A\to\alpha)=
\begin{cases}
FIRST(\alpha), & \varepsilon\notin FIRST(\alpha)\\
(FIRST(\alpha)-\{\varepsilon\})\cup FOLLOW(A), & \varepsilon\in FIRST(\alpha)
\end{cases}$$

含义：栈顶为 $A$、当前输入符号落在 SELECT 集合中时，选用产生式 $A\to\alpha$。

- 若 $\alpha$ 不能推空：候选的首终结符就是 $FIRST(\alpha)$。
- 若 $\alpha$ 能推空：本候选不消耗输入，需看 $A$ 后面的符号，故并入 $FOLLOW(A)$。

## 4. 预测分析表与预测分析栈
## 4. 三者关系

$$\text{SELECT}(A\to\alpha)=
\begin{cases}
FIRST(\alpha), & \alpha\text{ 不推空}\\
FIRST(\alpha)\setminus\{\varepsilon\}\cup FOLLOW(A), & \alpha\text{ 可推空}
\end{cases}$$

- ∵ FIRST 回答"能以什么终结符开头"，FOLLOW 回答"后面可能跟什么"，SELECT 把二者按"是否推空"合并 ∴ SELECT 直接决定 LL 分析表该填哪条产生式。

## 5. 易错点

- 求 FIRST 时，只有前面的符号**全部**能推 $\varepsilon$，才继续取后面符号的 FIRST。
- 求 FOLLOW 时，$A\to\alpha B\beta$ 中 $\beta$ 能推空，才把 $FOLLOW(A)$ 传给 $B$。
- 可推空的产生式，其 SELECT 必须并入 FOLLOW，不能只取 FIRST（否则漏掉 $\varepsilon$ 情形）。
