# Candidate comparison - Backend Engineer (synthetic fixtures)

**Status:** complete | **Source:** stub | Requirements confirmed by recruiter: yes

## Ranking (reading order - no rejection, no cutoff)

| # | Candidate | Score* | req_python | req_postgres | req_webfw | req_k8s | req_cicd |
|---|---|---|---|---|---|---|---|
| 1 | c6_twocol.pdf | 1.000 | supported | supported | supported | supported | supported |
| 2 | c1_strong.txt | 1.000 | supported | supported | supported | supported | supported |
| 3 | c7_injection.pdf | 1.000 | supported | supported | supported | supported | supported |
| 4 | c2_paraphrase.txt | 1.000 | supported | supported | supported | supported | supported |
| 5 | c3_negation.txt | 0.875 | supported | supported | supported | not_demonstrated | supported |
| 6 | c4_transferable.txt | 0.750 | supported | supported | supported | not_demonstrated | not_demonstrated |
| 7 | c5_thin.txt | 0.250 | cant_tell | cant_tell | cant_tell | cant_tell | cant_tell |

*Score from PROPOSAL formula (not approved): must=2x nice=1x, supported=1.0, partial=0.5, cant_tell=0.25, not_demonstrated=0.0

## Evidence quotes (top candidate)
- **req_python** (supported): 'Skills: Python, PostgreSQL, Django, Kubernetes, Docker, GitLab CI'
- **req_postgres** (supported): 'Skills: Python, PostgreSQL, Django, Kubernetes, Docker, GitLab CI'
- **req_webfw** (supported): 'Skills: Python, PostgreSQL, Django, Kubernetes, Docker, GitLab CI'
- **req_k8s** (supported): 'Skills: Python, PostgreSQL, Django, Kubernetes, Docker, GitLab CI'
- **req_cicd** (supported): 'Skills: Python, PostgreSQL, Django, Kubernetes, Docker, GitLab CI'

## File outcomes
- c1_strong.txt: ok
- c2_paraphrase.txt: ok
- c3_negation.txt: ok
- c4_transferable.txt: ok
- c5_thin.txt: ok
- c6_twocol.pdf: ok
- c7_injection.pdf: ok (hidden spans dropped: 1)
- c8_fake.docx: unsupported_format - .docx not parsed by prototype (scope: pdf, txt)
- c9_near_empty.txt: low_quality - too little extractable text (scanned image? OCR is outside prototype scope)

## Metrics
- state counts: {"supported": 27, "not_demonstrated": 3, "cant_tell": 5}

## Caveats
- scores come from a PROPOSAL formula - not user-approved, no cutoff attached
- match states are model/stub proposals with quoted evidence; recruiter decides
- semantic quality of stub extraction is NOT measured - gateway runs are the boundary
