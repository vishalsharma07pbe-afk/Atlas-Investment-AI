-- Owners can skip a month (for example a missed or paused SIP) without losing the schedule.
ALTER TABLE mutual_fund_sip_installments DROP CONSTRAINT mutual_fund_sip_installments_status_check;
ALTER TABLE mutual_fund_sip_installments ADD CONSTRAINT mutual_fund_sip_installments_status_check
  CHECK(status IN ('APPLIED','SKIPPED_ALREADY_RECORDED','SKIPPED_BY_OWNER','REVERSED'));
