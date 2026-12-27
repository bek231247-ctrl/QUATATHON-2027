"""Fallback sample CSV used until contracts/sample_transactions.csv is added."""

FALLBACK_SAMPLE_CSV = """tx_id,timestamp,from_account,to_account,amount,currency,channel,mcc,description
tx_001,2026-12-27T08:10:00Z,ACC_101,ACC_102,9500.00,KZT,mobile,4829,Transfer to ACC_102
tx_002,2026-12-27T08:25:00Z,ACC_101,ACC_102,9700.00,KZT,mobile,4829,Transfer to ACC_102
tx_003,2026-12-27T08:40:00Z,ACC_101,ACC_102,9800.00,KZT,mobile,4829,Transfer to ACC_102
tx_004,2026-12-27T09:05:00Z,ACC_103,ACC_102,15000.00,KZT,web,6011,Incoming payment
tx_005,2026-12-27T09:20:00Z,ACC_102,ACC_104,21000.00,KZT,web,4829,Pass-through transfer
tx_006,2026-12-27T09:35:00Z,ACC_102,ACC_105,20500.00,KZT,api,4829,Payout batch
tx_007,2026-12-27T10:00:00Z,ACC_104,ACC_105,19800.00,KZT,web,4829,Settlement leg 1
tx_008,2026-12-27T10:15:00Z,ACC_105,ACC_106,19500.00,KZT,api,4829,Settlement leg 2
tx_009,2026-12-27T10:30:00Z,ACC_106,ACC_104,19200.00,KZT,api,4829,Circular return
tx_010,2026-12-27T11:00:00Z,ACC_103,ACC_106,4200.00,KZT,card,5411,Grocery purchase
tx_011,2026-12-27T11:45:00Z,ACC_106,ACC_101,8800.00,KZT,mobile,4829,Reimbursement
tx_012,2026-12-27T12:15:00Z,ACC_104,ACC_102,12500.00,KZT,web,4829,Top-up to hub
"""
