"""The free deep check's proof-of-work challenges."""

from unfret.deep_pow import DeepChallenges


def test_a_challenge_with_a_non_ascii_mac_is_refused_not_an_error() -> None:
    challenges = DeepChallenges(secret="s", bits=0, ttl_s=60, clock=lambda: 1000.0)
    challenge, _, _ = challenges.issue()
    body = challenge.rpartition(".")[0]
    assert challenges.redeem(body + ".é", "1") is False
    assert challenges.redeem(challenge, "1") is True
