// The Zomato, Swiggy and EazyDiner links on a stop. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { bookingArea, bookingLinks, inIndia } = await loadSource('lib/bookingLinks.ts')

const olive = {
  name: 'Olive Bistro & Bar',
  address: 'Durgam Cheruvu, Road 46, Jubilee Hills, Hyderabad 500033',
  lat: 17.4301,
  lng: 78.3893,
}

const query = (link) => new URL(link.href).searchParams.get('q')

test('a restaurant in India gets one link per service', () => {
  const links = bookingLinks(olive, 'restaurant')
  assert.deepEqual(
    links.map((link) => link.platform),
    ['zomato', 'swiggy', 'eazydiner'],
  )
  assert.deepEqual(
    links.map((link) => link.label),
    ['Zomato', 'Swiggy', 'EazyDiner'],
  )
  for (const link of links) {
    const url = new URL(link.href)
    assert.equal(url.origin + url.pathname, 'https://www.google.com/search')
  }
})

test('each search names the place and its area, and stays on one site', () => {
  const [zomato, swiggy, eazydiner] = bookingLinks(olive, 'restaurant')
  assert.equal(
    query(zomato),
    'Olive Bistro & Bar Road 46 Jubilee Hills Hyderabad site:zomato.com',
  )
  assert.equal(
    query(swiggy),
    'Olive Bistro & Bar Road 46 Jubilee Hills Hyderabad dineout site:swiggy.com',
  )
  assert.equal(
    query(eazydiner),
    'Olive Bistro & Bar Road 46 Jubilee Hills Hyderabad site:eazydiner.com',
  )
})

test('cafes and bars get them too; sights and things to do do not', () => {
  assert.equal(bookingLinks(olive, 'cafe').length, 3)
  assert.equal(bookingLinks(olive, 'bar').length, 3)
  for (const category of ['attraction', 'activity', 'other']) {
    assert.deepEqual(bookingLinks(olive, category), [], category)
  }
})

test("the area is the address's last three parts, without country or postcode", () => {
  for (const [address, area] of [
    [
      'Plot 1, Road No. 36, Jubilee Hills, Hyderabad, Telangana 500033, India',
      'Jubilee Hills Hyderabad Telangana',
    ],
    [
      '93/A, 4th B Cross Road, 5th Block, Koramangala, Bengaluru 560095',
      '5th Block Koramangala Bengaluru',
    ],
    ['Sector 29, Gurugram, Haryana 122001, India', 'Sector 29 Gurugram Haryana'],
    // A door number says nothing a search can use.
    ['3-6-199/1, Himayatnagar, Hyderabad 500029', 'Himayatnagar Hyderabad'],
    ['93/A, Koramangala, Bengaluru 560095', 'Koramangala Bengaluru'],
    ['#12, 80 Feet Road, Indiranagar, Bengaluru', '80 Feet Road Indiranagar Bengaluru'],
    ['Hyderabad 500002', 'Hyderabad'],
    ['', ''],
    [null, ''],
    [undefined, ''],
  ]) {
    assert.equal(bookingArea(address), area, String(address))
  }
})

test('a place outside India gets no links', () => {
  const abroad = [
    // Google's address names the country.
    { name: 'Dishoom', address: '12 Upper St Martin\'s Lane, London WC2H 9FB, UK', lat: 51.51, lng: -0.127 },
    // Inside the rough box around India, and not in India.
    { name: 'OR2K', address: 'Mandala Street, Thamel, Kathmandu 44600, Nepal', lat: 27.715, lng: 85.311 },
    { name: 'Nando\'s', address: 'Gulshan Avenue, Dhaka 1212, Bangladesh', lat: 23.78, lng: 90.416 },
    // A foreign number wins over everything else.
    { ...olive, phone: '+977 1 4700000' },
    { ...olive, phone: '+1 415 555 0100' },
    // Nothing to go on.
    { name: 'Somewhere', address: '', lat: 17.43, lng: 78.39 },
    // A six-digit code, far from India.
    { name: 'Hutong', address: 'Chaoyang, Beijing 100020', lat: 39.92, lng: 116.44 },
  ]
  for (const place of abroad) {
    assert.equal(inIndia(place), false, place.name + ' ' + (place.phone ?? ''))
    assert.deepEqual(bookingLinks(place, 'restaurant'), [])
  }
})

test('India is told by the number, the country or the PIN code', () => {
  for (const place of [
    olive,
    { ...olive, address: 'Jubilee Hills, Hyderabad, Telangana 500033, India' },
    { ...olive, address: 'Jubilee Hills, Hyderabad, Telangana, India' },
    { ...olive, address: '', phone: '+91 40 2355 0000' },
    { ...olive, address: '', phone: '+914023550000' },
    { ...olive, phone: null },
  ]) {
    assert.equal(inIndia(place), true, JSON.stringify(place))
  }
})

test('nothing in a name can steer the search somewhere else', () => {
  const [link] = bookingLinks(
    {
      ...olive,
      name: 'Cafe -zomato site:elsewhere.example "free" inurl:x OR <b>',
      address: 'intitle:x, -site:zomato.com, Hyderabad 500033',
    },
    'cafe',
  )
  const q = query(link)
  assert.equal(
    q,
    'Cafe zomato site elsewhere.example free inurl x OR b intitle x site zomato.com Hyderabad site:zomato.com',
  )
  // The only colon left is ours.
  assert.equal(q.split(':').length, 2)
  assert.ok(!/(^|\s)-/.test(q))
})

test('a name in another script is kept; an empty one gets no links', () => {
  const [link] = bookingLinks({ ...olive, name: 'कैफ़े निलोफर' }, 'cafe')
  assert.ok(query(link).startsWith('कैफ़े निलोफर '))
  assert.deepEqual(bookingLinks({ ...olive, name: '  ' }, 'cafe'), [])
  assert.deepEqual(bookingLinks({ ...olive, name: '::""' }, 'cafe'), [])
  assert.deepEqual(bookingLinks({ ...olive, name: undefined }, 'cafe'), [])
})

test('a very long name is cut, not sent whole', () => {
  const [link] = bookingLinks({ ...olive, name: 'Biryani '.repeat(40) }, 'restaurant')
  assert.ok(query(link).length < 220)
})
