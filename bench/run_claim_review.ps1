param(
    [string]$Distribution='Ubuntu',
    [string]$ProjectPath='/home/bigi93/projects/cRAG',
    [string]$OutputPath='docs/benchmarks/quality-qwen-current-20261206-50'
)
$cragClaimKey=[Environment]::GetEnvironmentVariable('GROQ_API_KEY','User')
if (-not $cragClaimKey) { $cragClaimKey=[Environment]::GetEnvironmentVariable('GROQ_API_KEY','Process') }
if (-not $cragClaimKey) { throw 'Please configure GROQ_API_KEY in Windows User or Process environment.' }
try {
    $cragClaimEnvelope=@{api_key=$cragClaimKey} | ConvertTo-Json -Compress
    $cragClaimEnvelope | wsl -d $Distribution --cd $ProjectPath -- python3 -u bench/claim_review_entrypoint.py --out $OutputPath
    $cragClaimExitCode=$LASTEXITCODE
} finally {
    Remove-Variable cragClaimKey,cragClaimEnvelope -ErrorAction SilentlyContinue
}
exit $cragClaimExitCode
