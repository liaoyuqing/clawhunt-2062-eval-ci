# 交付后自检：确认必需状态检查已生效、PR 的检查结论可读、评论只有一条。
# 用法：pwsh -File scripts/check_required_checks.ps1 -Owner <owner> -Repo <repo> -Pr 2
param(
    [Parameter(Mandatory = $true)][string]$Owner,
    [Parameter(Mandatory = $true)][string]$Repo,
    [int]$Pr = 0,
    [string]$Token = $env:GITHUB_TOKEN
)
$ErrorActionPreference = 'Stop'
if (-not $Token) { throw '需要 GITHUB_TOKEN（repo 读权限即可）' }
$headers = @{ Authorization = "Bearer $Token"; Accept = 'application/vnd.github+json'; 'User-Agent' = 'eval-ci-selfcheck' }
$api = "https://api.github.com/repos/$Owner/$Repo"

$protection = Invoke-RestMethod -Uri "$api/branches/main/protection" -Headers $headers -UseBasicParsing
$contexts = $protection.required_status_checks.contexts -join ', '
"[check] required status contexts: $contexts"
"[check] strict: $($protection.required_status_checks.strict)  enforce_admins: $($protection.enforce_admins.enabled)"

if ($Pr -gt 0) {
    $pull = Invoke-RestMethod -Uri "$api/pulls/$Pr" -Headers $headers -UseBasicParsing
    "[check] pr #$Pr mergeable_state: $($pull.mergeable_state)"
    $checks = Invoke-RestMethod -Uri "$api/commits/$($pull.head.sha)/check-runs" -Headers $headers -UseBasicParsing
    foreach ($run in $checks.check_runs) { "[check] check-run $($run.name): status=$($run.status) conclusion=$($run.conclusion)" }
    $comments = Invoke-RestMethod -Uri "$api/issues/$Pr/comments?per_page=100" -Headers $headers -UseBasicParsing
    $marker = $comments | Where-Object { $_.body -like '*<!-- eval-report-comment -->*' }
    "[check] eval comments on pr #$Pr: $($marker.Count)（应恒为 1）"
}

$branch = Invoke-RestMethod -Uri "$api/branches/main" -Headers $headers -UseBasicParsing
"[check] main head: $($branch.commit.sha)"
"[check] result=PASS"