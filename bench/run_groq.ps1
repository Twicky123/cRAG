param(
    [string]$Distribution = 'Ubuntu',
    [string]$ProjectPath = '/home/bigi93/projects/cRAG',
    [int]$Samples = 100,
    [string]$OutputPath = ''
)
if (-not $OutputPath) { $OutputPath = 'docs/benchmarks/ragtruth-groq-' + (Get-Date -Format 'yyyyMMdd-HHmmss') }
$groqRunKey = [Environment]::GetEnvironmentVariable('GROQ_API_KEY','User')
if (-not $groqRunKey) { $groqRunKey = $env:GROQ_API_KEY }
if (-not $groqRunKey) { throw 'Set GROQ_API_KEY before running this experiment.' }
try {
    $groqRunInput = @{ api_key=$groqRunKey } | ConvertTo-Json -Compress
    $groqRunInput | wsl -d $Distribution --cd $ProjectPath -- python3 -u bench/groq_entrypoint.py --provider groq --model openai/gpt-oss-120b --samples $Samples --out $OutputPath
    if ($LASTEXITCODE -ne 0) { throw 'Experiment stopped; see the message above. Frozen checkpoints are preserved.' }
} finally {
    Remove-Variable groqRunKey,groqRunInput -ErrorAction SilentlyContinue
}
