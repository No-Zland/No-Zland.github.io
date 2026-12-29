---
created: 2026-12-29 17:48
---
# 05 正规式、NFA 与 DFA

## 1. 正规式与正规集

递归定义：$\varepsilon$、$\varnothing$、单个 $a\in\Sigma$ 是正规式；若 $U,V$ 是正规式，则 $U\mid V$（或）、$UV$（连接）、$U^*$（闭包）也是。

- 优先级：$*$（闭包）$>$ 连接（省略）$>$ $\mid$（或）。
- 例："不以 $a$ 开头、以 $aa$ 结尾"：$b(a\mid b)^*aa$。
- 运算律：交换、结合、分配、$\varepsilon U=U\varepsilon=U$。

## 2. 有限自动机五元组

$$M=(S,\Sigma,\delta,S_0,F)$$

| | DFA | NFA |
|---|---|---|
| 转移函数 | $\delta:S\times\Sigma\to S$（单值） | $\delta:S\times\Sigma^*\to 2^S$（到状态集合） |
| 同一字符 | 唯一后继 | 可多个后继，可有 $\varepsilon$ 边 |
| 初态 | 唯一 $S_0$ | 可为状态集合 |

- ∵ NFA 允许"一个状态、一个字符"分叉到多个状态，且允许 $\varepsilon$ 空转移 ∴ 写起来简洁，但直接模拟要走多条路径。
- ∵ 任意 NFA 都存在等价 DFA（子集法）∴ 二者识别能力相同，DFA 用于高效执行。

## 3. 词法分析中的位置

- ∵ 单词构成规则无嵌套、可用正则描述 ∴ 词法分析用正规式描述，再转成 NFA/DFA 识别。
- 词法分析输出 token 流（种别 + 属性），供语法分析使用。

## 4. 速记

- 正规式三运算：或 $\mid$、连接（省略）、闭包 $*$。
- DFA 每状态每字符唯一后继；NFA 可分叉、可 $\varepsilon$ 边。
- 等价链：正规式 $\Leftrightarrow$ NFA $\Leftrightarrow$ DFA $\Leftrightarrow$ 正规文法（详见 07）。
