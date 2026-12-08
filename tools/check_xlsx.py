import pandas as pd

df = pd.read_excel('result/parsed_deposits_2026-09-03_02-53-52.xlsx', sheet_name='3 месяца')

print('=== Unique values in column "3 месяца" ===')
print(df['3 месяца'].value_counts().head(30))

print()
print('=== Sample rows ===')
cols = ['Банк', 'Вклад', 'Ставка, % годовых', '3 месяца', 'Срок']
print(df[cols].head(30).to_string())

print()
print('Total rows:', len(df))
print('Unique 3-month rates:', df['3 месяца'].nunique())
print('Unique banks:', df['Банк'].nunique())

# Check for the 14.1% pattern
rate_14 = df[df['3 месяца'].astype(str).str.contains('14,1')]
if not rate_14.empty:
    print()
    print(f'=== Rows with 14,1% ({len(rate_14)} rows) ===')
    print(rate_14[cols].head(10).to_string())
