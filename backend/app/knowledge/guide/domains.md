---
title: Your own domain
summary: Add a domain to an environment, at AWS or on your own server.
---

## Every environment has an address

At AWS each environment gets an address with HTTPS from its first deployment. A domain of your own is optional.

## Add a domain at AWS

Open the environment, then **Domain**, and enter the name, for example `shop.example.com`. CloudPilot shows a DNS record that proves the domain is yours. Add it at your DNS provider; the page notices it. After the next deployment, add the second record, which points the domain to the application.

## The certificate is not issued

The DNS record has to be there within 72 hours. Compare name and value with the page; some providers add the domain to the name by themselves. Remove the domain here and add it again to start over.

## Add a domain on your own server

Point the domain to the server's address with an A record and open ports 80 and 443. The certificate is made when the first visitor comes, and renewed by itself.
