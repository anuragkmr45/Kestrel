"""K36. Run with --app-only --loopback --pattern load_withdrawal.py on an empty cluster."""

from tests.paired.test_drill import RecoveryCase


class LoadWithdrawal(RecoveryCase):
    async def test_twenty_owners_and_one_original(self):
        await self.recover(under_load=True)
