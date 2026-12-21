$ErrorActionPreference='Stop'
$taskRoot=$PSScriptRoot
$sdkRoot=Join-Path $env:LOCALAPPDATA 'Android/Sdk'
$javaBin='C:/Program Files/Android/Android Studio/jbr/bin'
$tools=Join-Path $sdkRoot 'build-tools/34.0.0'
$platform=Join-Path $sdkRoot 'platforms/android-34/android.jar'
$build=Join-Path $taskRoot 'build'
New-Item -ItemType Directory -Force -Path $build,(Join-Path $build 'classes'),(Join-Path $build 'dex') | Out-Null
function Run-Checked($program,$arguments){& $program @arguments;if($LASTEXITCODE -ne 0){throw "Build failed: $program"}}
Run-Checked (Join-Path $tools 'aapt2.exe') @('link','-I',$platform,'--manifest',(Join-Path $taskRoot 'AndroidManifest.xml'),'-o',(Join-Path $build 'unsigned.apk'))
Run-Checked (Join-Path $javaBin 'javac.exe') @('--release','11','-encoding','UTF-8','-classpath',$platform,'-d',(Join-Path $build 'classes'),(Join-Path $taskRoot 'src/tw/miracle77/reminder/MainActivity.java'))
$classFiles=@(Get-ChildItem (Join-Path $build 'classes') -Filter '*.class' -Recurse | ForEach-Object FullName)
$env:JAVA_HOME=Split-Path $javaBin
Run-Checked (Join-Path $tools 'd8.bat') (@('--lib',$platform,'--min-api','26','--output',(Join-Path $build 'dex'))+$classFiles)
Push-Location (Join-Path $build 'dex')
try{Run-Checked (Join-Path $javaBin 'jar.exe') @('uf',(Join-Path $build 'unsigned.apk'),'classes.dex')}finally{Pop-Location}
Run-Checked (Join-Path $tools 'zipalign.exe') @('-f','4',(Join-Path $build 'unsigned.apk'),(Join-Path $build 'aligned.apk'))
$key=Join-Path $build 'test-signing.jks'
if(!(Test-Path -LiteralPath $key)){Run-Checked (Join-Path $javaBin 'keytool.exe') @('-genkeypair','-keystore',$key,'-storepass','android','-keypass','android','-alias','test','-dname','CN=Miracle77 local test','-keyalg','RSA','-validity','3650')}
Run-Checked (Join-Path $tools 'apksigner.bat') @('sign','--ks',$key,'--ks-key-alias','test','--ks-pass','pass:android','--out',(Join-Path $build 'miracle77-reminder-test.apk'),(Join-Path $build 'aligned.apk'))
Run-Checked (Join-Path $tools 'apksigner.bat') @('verify','--verbose',(Join-Path $build 'miracle77-reminder-test.apk'))
Write-Output (Join-Path $build 'miracle77-reminder-test.apk')
