# paper-trader

An automated trading robot that trades **fake money only** (Alpaca paper trading)
until a strategy has proven itself over many weeks.

## Rules
1. Paper (fake money) only. The paper server address is fixed in code.
2. Keys live in GitHub secrets, never in code or chat.
3. Real money only if pre-agreed results are hit **and** Tony says yes.

## Plan
1. Set up: connect to Alpaca paper (now)
2. Data: pull past prices
3. Ideas: pick 2 or 3 simple trading rules
4. Backtest: test the rules on years of old prices
5. Paper trade: run the best rule with fake money for 4 to 8+ weeks
6. Go live: only if the rules are met and Tony approves
