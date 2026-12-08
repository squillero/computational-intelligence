# Sweepstone: the Rules

- The deck consists of one card for each integer value from $1$ to $C$.
- The table is initially empty.
- Each player receives $c_p$ cards (the remaining $C - 2 c_p$ cards are discarded and not used during the game).
- Players alternate turns. On each turn, a player selects one card from its hand and plays it face-up. Let the value of the played card be $v$.
- If there exists a subset of cards currently on the table whose values sum exactly to $v$, the cards are *captured*: the played card and the subset of cards are added to the player's collection.
  - In case of ambiguity: the subset is the one containing the minimum possible number of cards; if several minimum-size subsets exist, the subset is the one containing the smallest card.
- If there are no subset of cards currently on the table whose values sum exactly to $v$, the played card remains on the table.
- The game ends when both players have played all $c_p$ cards. 
- The cards on the table at the end of the game are discarded.
- Each player scores the cards in its collection according to the following rules:
  - by default, a card contributes its face value;
  - if a card's value is a power of two, its contribution is doubled;
  - if a card's value is prime, its contribution is negated;
  - for example, $4$ contributes $8$, $7$ contributes $−7$, and $2$ (being both prime and a power of two) contributes $−4$.
- The player's final score is the sum of the values associated with all collected cards.
- The player with the highest score wins. Equal scores result in a draw.

## Example

Suppose the table contains $T = \{1, 2, 3, 4, 5, 8, 9\}$. If a player plays card $v=10$, the subset of cards that whose sum is $10$ are:

- $\{1,9\}$ with a score of $1+9=10$
- $\{2,8\}$ with a score of $-4+16=12$
- $\{1,4,5\}$ with a score of $1+8-5=4$
- $\{2,3,5\}$ with a score of $-4-3-5=-12$

The first two captures use 2 cards, which is fewer than the third and forth. Comparing $\{1,9\}$ and $\{2,8\}$, the former is selected because it contains the smallest card. Therefore the player captures $\{1,9,10\}$, including the played card.

## Values of the first 15 cards

| Card | Value |
|:----:|:-----:|
| 1| 1 |
| 2| -4 |
| 3| -3 |
| 4| 8 |
| 5| -5 |
| 6| 6 |
| 7| -7 |
| 8| 16 |
| 9| 9 |
| 10| 10 |
| 11| -11 |
| 12| 12 |
| 13| -13 |
| 14| 14 |
| 15| 15 |
