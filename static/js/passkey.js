// Passkeys: verständliche Meldung statt stiller Fehler (allauth meldet sie nur in der Konsole).
(function () {
  function meldung (text) {
    const ziel = document.getElementById('passkey-meldung')
    if (ziel) { ziel.textContent = text; ziel.hidden = false }
  }

  document.addEventListener('allauth.error', function (e) {
    e.preventDefault()
    const name = (e.detail && e.detail.exception && e.detail.exception.name) || ''
    if (name === 'NotAllowedError' || name === 'AbortError') {
      meldung('Abgebrochen oder die Zeit ist abgelaufen. Bitte versuchen Sie es noch einmal.')
    } else if (name === 'InvalidStateError') {
      meldung('Auf diesem Gerät ist für Ihr Konto bereits ein Passkey gespeichert.')
    } else if (name === 'NotSupportedError' || name === 'SecurityError') {
      meldung('Dieser Browser oder dieses Gerät unterstützt hier keine Passkeys.')
    } else {
      meldung('Das hat nicht geklappt. Bitte versuchen Sie es noch einmal.')
    }
  })

  document.addEventListener('DOMContentLoaded', function () {
    if (!window.PublicKeyCredential) {
      document.querySelectorAll('[data-passkey]').forEach(function (knopf) { knopf.disabled = true })
      meldung('Dieser Browser unterstützt keine Passkeys. Bitte verwenden Sie die Authenticator-App ' +
              'oder einen aktuellen Browser.')
    }
  })
})()
