// Mejoras sobre páginas que ya funcionan sin JavaScript.

const dosCifras = (n) => String(n).padStart(2, '0');
const comoHora = (n) => `${dosCifras(Math.floor(n))}:${dosCifras(Math.round((n % 1) * 60))}`;

// Elegir la fecha basta: no hace falta pulsar otro botón.
document.querySelectorAll('[data-enviar]').forEach((campo) => campo.addEventListener('change', () => campo.value && campo.form.submit()));

// En el celular el menú se desplaza de lado: se acerca hasta la página actual.
document.querySelector('.cabecera nav [aria-current]')?.scrollIntoView({ inline: 'center', block: 'nearest' });

// El menú de la cuenta se cierra al tocar fuera o con Escape.
const cerrarMenu = (evento) => document.querySelectorAll('.menu[open]').forEach((menu) => {
  if (evento.key === 'Escape' || (evento.type === 'click' && !menu.contains(evento.target))) menu.open = false;
});
document.addEventListener('click', cerrarMenu);
document.addEventListener('keydown', cerrarMenu);

// Pregunta antes de lo que no se puede deshacer.
document.querySelectorAll('form[data-confirmar]').forEach((formulario) => {
  formulario.addEventListener('submit', (evento) => {
    evento.preventDefault();
    const dialogo = document.createElement('dialog');
    const texto = document.createElement('p');
    const botones = document.createElement('div');
    const [no, si] = ['Volver', formulario.dataset.boton].map((rotulo) => {
      const boton = document.createElement('button');
      boton.type = 'button';
      boton.className = 'boton';
      boton.textContent = rotulo;
      botones.append(boton);
      return boton;
    });
    texto.textContent = formulario.dataset.confirmar;
    botones.className = 'acciones';
    si.classList.add('boton--peligro');
    no.addEventListener('click', () => dialogo.close());
    si.addEventListener('click', () => formulario.submit());
    dialogo.addEventListener('close', () => dialogo.remove());
    dialogo.append(texto, botones);
    document.body.append(dialogo);
    dialogo.showModal();
  });
});

// Tablero: al señalar un hueco aparece la reserva que se crearía, y un clic la abre ya llena.
document.querySelectorAll('.fila[data-nueva] .pista').forEach((pista) => {
  const estilo = getComputedStyle(pista);
  const [desde, horas] = ['--desde', '--horas'].map((v) => Number(estilo.getPropertyValue(v)));
  const numero = (el, v) => Number(el.style.getPropertyValue(v));
  const ocupado = [...pista.querySelectorAll('.cerrado, .bloque--aprobada')].map((el) => [numero(el, '--i'), numero(el, '--f')]);
  const ahora = pista.querySelector('.ahora');
  if (ahora) ocupado.push([desde, numero(ahora, '--i')]);
  const fantasma = document.createElement('li');
  fantasma.className = 'fantasma';
  fantasma.setAttribute('aria-hidden', 'true');

  const hueco = (evento) => {
    if (evento.target.closest('.bloque')) return null;
    const caja = pista.getBoundingClientRect();
    const inicio = Math.floor((desde + ((evento.clientX - caja.left) / caja.width) * horas) * 2) / 2;
    if (ocupado.some(([i, f]) => inicio < f && inicio + 0.5 > i)) return null;
    const fin = Math.min(inicio + 1, desde + horas, ...ocupado.map(([i]) => i).filter((i) => i > inicio));
    return [inicio, fin];
  };
  pista.addEventListener('pointermove', (evento) => {
    const h = evento.pointerType === 'mouse' && hueco(evento);
    pista.style.cursor = h ? 'pointer' : '';
    if (!h) { fantasma.remove(); return; }
    fantasma.style.setProperty('--i', h[0]);
    fantasma.style.setProperty('--f', h[1]);
    fantasma.textContent = comoHora(h[0]);
    if (!fantasma.isConnected) pista.append(fantasma);
  });
  pista.addEventListener('pointerleave', () => fantasma.remove());
  pista.addEventListener('click', (evento) => {
    const h = hueco(evento);
    if (h) location.href = `${pista.parentElement.dataset.nueva}&hora_inicio=${comoHora(h[0])}&hora_fin=${comoHora(h[1])}`;
  });
});

// Formulario de reserva: muestra cómo está ese día y si el horario escrito está libre.
const formulario = document.querySelector('form[data-dia]');
if (formulario) {
  const { espacio, fecha, hora_inicio: inicio, hora_fin: fin } = formulario.elements;
  const zona = document.getElementById('dia');
  let turno = 0;
  const consultar = async () => {
    zona.hidden = !(espacio.value && fecha.value);
    if (zona.hidden) return;
    const mio = ++turno;
    const datos = new URLSearchParams({ fecha: fecha.value, hora_inicio: inicio.value, hora_fin: fin.value, excluir: formulario.dataset.excluir || '' });
    try {
      const respuesta = await fetch(`${formulario.dataset.dia.replace('/0/', `/${espacio.value}/`)}?${datos}`);
      if (mio !== turno) return; // ya se pidió otra consulta más nueva
      if (!respuesta.ok) throw new Error();
      zona.innerHTML = await respuesta.text();
    } catch {
      if (mio === turno) zona.textContent = 'No se pudo consultar ese día. Al enviar se comprobará el horario.';
    }
  };
  inicio.addEventListener('change', () => {
    const [h, m] = inicio.value.split(':').map(Number);
    if (inicio.value && (!fin.value || fin.value <= inicio.value) && h < 23) fin.value = `${dosCifras(h + 1)}:${dosCifras(m)}`;
  });
  [espacio, fecha, inicio, fin].forEach((campo) => campo.addEventListener('change', consultar));
  consultar();
}
