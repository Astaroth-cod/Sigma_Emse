// ==============================================================================
// ARCHIVO: static/js/sigma.js
// PROPÓSITO: Mejoras de experiencia de usuario en formularios chilenos:
// - Formatea automáticamente el RUT con puntos y guion al salir del campo.
// - Convierte a mayúsculas en tiempo real las patentes y códigos internos.
// ==============================================================================
document.addEventListener('DOMContentLoaded', function () {
  // Formateo automático de RUT chileno al perder el foco (blur)
  const rutInputs = document.querySelectorAll('input[name="rut"]');
  rutInputs.forEach(function (input) {
    input.addEventListener('blur', function () {
      let clean = input.value.replace(/[^0-9kK]/g, '').toUpperCase();
      if (clean.length >= 2) {
        let body = clean.slice(0, -1);
        let dv = clean.slice(-1);
        body = body.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
        input.value = body + '-' + dv;
      }
    });
  });

  // Conversión automática a mayúsculas para patentes y códigos internos
  const upperInputs = document.querySelectorAll('input[name="patente"], input[name="codigo_interno"]');
  upperInputs.forEach(function (input) {
    input.addEventListener('input', function () {
      input.value = input.value.toUpperCase();
    });
  });
});