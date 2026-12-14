"""Toll Domain profiles: what a TD is, parsed and validated once from td_transaction_config.json.

Standard library only, and no file, key or beacon access at import.
"""
from collections.abc import Collection
from dataclasses import dataclass

VALID_SECURITY_NORMS = ('TIS_decimal', 'EN15509')
VALID_SECURITY_LEVELS = ('0', '1')


@dataclass(frozen=True)
class TollDomainProfile:
    key: str                            # Config key: selects the master keys, names the transaction files
    label: str                          # Short name for display, may be empty
    name: str                           # Detailed name for display, may be empty
    transaction: str                    # Registered transaction name, e.g. "cardme_transaction"
    security_norm: str                  # "TIS_decimal" | "EN15509"
    security_level: int                 # 0 | 1 (1: access credentials are sent)
    mand_applications: tuple[int, ...]  # AIDs of the BST


class InvalidTollDomainConfig(ValueError):
    pass


def load_profiles(config: dict, transactions: Collection[str]) -> dict[str, TollDomainProfile]:
    """Build the profiles by config key. `transactions` holds the registered transaction names."""
    return {
        key: _build_profile(key, td_conf, transactions)
        for key, td_conf in config['td_conf_by_td_name'].items()
    }


def _build_profile(key: str, td_conf: dict, transactions: Collection[str]) -> TollDomainProfile:
    try:
        label = td_conf['label']
        name = td_conf['name']
        transaction = td_conf['default_transaction_type']
        security_profile = td_conf['security_profile']
        mand_applications = tuple(td_conf['mandApplications'])
    except KeyError as exc:
        raise InvalidTollDomainConfig(f'TD ({key}): missing field {exc}') from exc

    if transaction not in transactions:
        raise InvalidTollDomainConfig(f'TD ({key}): unknown transaction ({transaction}), use one of {sorted(transactions)}')

    # e.g. "EN15509_level_1" -> "EN15509", "1"
    norm, _, level = security_profile.partition('_level_')
    if norm not in VALID_SECURITY_NORMS or level not in VALID_SECURITY_LEVELS:
        raise InvalidTollDomainConfig(f'TD ({key}): invalid security profile ({security_profile})')

    return TollDomainProfile(
        key=key,
        label=label,
        name=name,
        transaction=transaction,
        security_norm=norm,
        security_level=int(level),
        mand_applications=mand_applications,
    )
