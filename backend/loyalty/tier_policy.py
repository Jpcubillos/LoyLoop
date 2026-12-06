"""LL-17: local level rules, independent from customer segments and global XP."""
DEFAULT_THRESHOLDS = (100, 250, 500)
LEVELS = ('Miembro', 'Frecuente', 'Distinguido', 'VIP')


def validate_thresholds(values):
    if not isinstance(values, (list, tuple)) or len(values) != 3:
        raise ValueError('Se requieren tres umbrales.')
    if any(type(v) is not int or not 1 <= v <= 2147483647 for v in values) or not values[0] < values[1] < values[2]:
        raise ValueError('Los umbrales deben ser enteros positivos estrictamente crecientes.')
    return tuple(values)


def current_policy(business=None):
    history = getattr(business, 'local_tier_rules', None) or []
    if not history:
        return {'version': 1, 'thresholds': list(DEFAULT_THRESHOLDS), 'effectiveFrom': None}
    rule = history[-1]
    return {'version': rule['version'], 'thresholds': list(validate_thresholds(rule['thresholds'])), 'effectiveFrom': rule['effectiveFrom']}


def level_progress(points, thresholds=DEFAULT_THRESHOLDS):
    thresholds = validate_thresholds(thresholds)
    points = max(0, points)
    index = sum(points >= value for value in thresholds)
    return {'tier': LEVELS[index], 'nextTier': LEVELS[index+1] if index < 3 else None,
            'pointsToNextTier': thresholds[index]-points if index < 3 else None}


def member_progress(points, business=None):
    policy = current_policy(business)
    return {**level_progress(points, policy['thresholds']), 'tierRuleVersion': policy['version']}
