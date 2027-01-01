"""Pure monthly basic-pay proration; attendance and adjustment rates are inputs."""


def monthly_basic_amount(wage, policy, calendar_days, covered_days, pay_days,
                         scheduled_days=None):
    """Return (basic, allocation rate per eligible paid day) for one local month.

    pay_days is the sum of normal pay fractions (at most one per date).
    For exclude_weekly_offs it excludes non-holiday weekly-off dates.
    covered_days includes only dates inside both the contract and payslip.
    """
    if policy == 'exclude_weekly_offs':
        divisor = scheduled_days or 0
    elif policy == 'calendar':
        divisor = calendar_days
    elif policy == 'fixed_30_deduction':
        divisor = 30
    else:
        raise ValueError("Unsupported monthly basic-pay policy")

    if divisor <= 0 or pay_days <= 0 or covered_days <= 0:
        return 0.0, 0.0

    salary_days = pay_days
    if policy == 'fixed_30_deduction' and covered_days == calendar_days:
        # Apply the calendar adjustment once, only for a complete month of
        # contract and slip coverage. A wholly unpaid month must still pay zero.
        salary_days = 30 - (calendar_days - pay_days)

    salary_days = max(0.0, min(divisor, salary_days))
    basic = wage * salary_days / divisor
    # Allocate normal paid-off components within basic, not in addition to it.
    return basic, basic / pay_days
