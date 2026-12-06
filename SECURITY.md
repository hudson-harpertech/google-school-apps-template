# Security

Schools use this with student information, so please report security
problems privately rather than in a public issue: use GitHub's **Report a
vulnerability** (Security tab → Advisories). Say what you found, how to
reproduce it and which version you're running. This is a volunteer project
with no response-time commitment, but security reports come first.

## How it's designed

- **Sign-in:** every request reaches the app through Google's
  Identity-Aware Proxy. The app also checks IAP's signed header itself (key,
  issuer, this service's audience, expiry) and never trusts unsigned headers.
- **Roles:** from `roles.yaml`, changed only by reviewed pull request.
  Anything that fails to load or check denies access.
- **Cross-site requests:** changes whose Origin or Referer is another site
  are refused, and pages can't be framed by other sites.
- **Separation:** the live app and its preview each run as their own service
  account, with their own database (enforced by an IAM condition), secrets
  and image repository.
- **Deploys:** Cloud Build triggers with their own deploy accounts; no keys
  are stored anywhere. Pull request builds run the pull request's own code
  before review, so they use a deploy account that can reach only the
  preview copy.
- **Claude** works only through GitHub pull requests and holds no Google
  Cloud access. Branch rules and CODEOWNERS (see docs/GITHUB.md) are what
  enforce that.

## Your part

Each school runs and secures its own copy:

- Turn on the branch rules and CODEOWNERS in docs/GITHUB.md.
- Keep `access` and `roles.yaml` to the people who need them.
- Merge the monthly template-update pull requests promptly.
- Set `student_data: true` for any app that stores student information, and
  review those apps by their `review_by` date.
