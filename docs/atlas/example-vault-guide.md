# Transaction rollback

Test transaction rollback by writing a sample row inside a transaction, issuing
`ROLLBACK`, and checking that the sample row is absent afterwards.
