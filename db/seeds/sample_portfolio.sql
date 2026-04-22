-- Sample portfolio seed data for development/testing

INSERT OR IGNORE INTO users (user_id) VALUES ('user_dev');

INSERT OR IGNORE INTO user_cash (user_id, krw_balance, usd_balance)
VALUES ('user_dev', 7500000, 2000);

INSERT OR REPLACE INTO user_portfolio
    (user_id, ticker, market, name, sector, qty, avg_price, currency, acquired_date)
VALUES
    ('user_dev', '005930.KS', 'KR', '삼성전자',  'IT/반도체',  100, 72000,  'KRW', '2025-10-01'),
    ('user_dev', '000660.KS', 'KR', 'SK하이닉스', 'IT/반도체',   50, 185000, 'KRW', '2025-11-15'),
    ('user_dev', 'AAPL',      'US', 'Apple',       'Technology',  10, 175.00, 'USD', '2025-09-01'),
    ('user_dev', 'NVDA',      'US', 'NVIDIA',      'Technology',   5, 480.00, 'USD', '2025-12-01');
