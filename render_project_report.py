"""Use the installed Word PDF converter when bundled DOCX QA lacks LibreOffice."""
import importlib.util,os,subprocess,sys
from pathlib import Path

SKILL=Path('C:/Users/user/.codex/plugins/cache/openai-primary-runtime/documents/26.1025.11240/skills/documents')
spec=importlib.util.spec_from_file_location('canonical_docx_renderer',SKILL/'render_docx.py')
renderer=importlib.util.module_from_spec(spec);spec.loader.exec_module(renderer)
os.environ['PATH']='C:/Users/user/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin'+os.pathsep+os.environ.get('PATH','')

def word_pdf(doc_path,user_profile,convert_tmp_dir,stem,verbose):
    pdf_path=str(Path(convert_tmp_dir)/(stem+'.pdf'))
    env=os.environ.copy();env['REPORT_DOC_PATH']=str(Path(doc_path).resolve());env['REPORT_PDF_PATH']=pdf_path
    script=r'''
$ErrorActionPreference='Stop'
$word=$null; $document=$null; $owned=$false
try {
  $word=New-Object -ComObject Word.Application
  if ($word.Documents.Count -ne 0) { throw 'An isolated Word instance is required.' }
  $owned=$true
  $word.Visible=$false
  $word.DisplayAlerts=0
  $document=$word.Documents.Open($env:REPORT_DOC_PATH,$false,$true)
  $document.Repaginate()
  $null=$document.Fields.Update()
  Write-Output ('Pages: '+$document.ComputeStatistics(2))
  $document.ExportAsFixedFormat($env:REPORT_PDF_PATH,17)
} finally {
  if ($null -ne $document) { $document.Close(0); [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($document) }
  if ($null -ne $word) { if ($owned) { $word.Quit() }; [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($word) }
}
'''
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],env=env,capture_output=True,timeout=180)
    log=result.stdout.decode(errors='replace')+result.stderr.decode(errors='replace')
    if verbose:print(log,flush=True)
    return (pdf_path if result.returncode==0 and Path(pdf_path).exists() else '',log)

renderer.convert_to_pdf=word_pdf
if __name__=='__main__':renderer.main()
