const formulario = document.getElementById("decisao");
const aviso = document.getElementById("aviso");

formulario.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  aviso.textContent = "Enviando...";
  const resposta = await fetch(`/consertos/${formulario.dataset.conserto}/decisao`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${document.getElementById("token").value}`,
    },
    body: JSON.stringify({
      aprovado: evento.submitter.value === "true",
      comentario: document.getElementById("comentario").value,
    }),
  });
  if (resposta.ok) {
    location.reload();
  } else {
    aviso.textContent = (await resposta.json()).detail;
  }
});
