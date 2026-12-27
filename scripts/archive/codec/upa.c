// upa ROOT ARCHIVE: pack ROOT/Games as UPA3. Files the codecs already made pass through; the rest shares one history.
#define STEADY
#define RF 4
#define RS 7
#include "utm.h"
#define MIN(a,b) ((a)<(b)?(a):(b))
#define DEPTH 256
#define MAX(a,b) ((a)>(b)?(a):(b))
#include "ulz.h"
#include "ulzopt.h"
#include <dirent.h>
#include <sys/stat.h>
#include <pthread.h>
typedef struct{char name[512];u8*b;size_t n,head;int mode,cls;}Fl;static Fl*F;static int nf,cf;static char base[1024];
static u64 rl(u64 x,int r){return x<<r|x>>(64-r);}
static u64 xxh(const u8*p,size_t n){const u64 A=0x9E3779B185EBCA87ull,B=0xC2B2AE3D27D4EB4Full,C=0x165667B19E3779F9ull,D=0x85EBCA77C2B2AE63ull,E=0x27D4EB2F165667C5ull;const u8*e=p+n;u64 h;
 if(n>=32){u64 a=A+B,b=B,c=0,d=-A;while(p+32<=e){u64 v[4];memcpy(v,p,32);a=rl(a+v[0]*B,31)*A;b=rl(b+v[1]*B,31)*A;c=rl(c+v[2]*B,31)*A;d=rl(d+v[3]*B,31)*A;p+=32;}h=rl(a,1)+rl(b,7)+rl(c,12)+rl(d,18);u64 s[4]={a,b,c,d};for(int i=0;i<4;i++)h=(h^rl(s[i]*B,31)*A)*A+D;}else h=E;h+=n;
 while(p+8<=e){u64 v;memcpy(&v,p,8);h=rl(h^rl(v*B,31)*A,27)*A+D;p+=8;}if(p+4<=e){u32 v;memcpy(&v,p,4);h=rl(h^v*A,23)*B+C;p+=4;}while(p<e)h=rl(h^*p++*E,11)*A;h^=h>>33;h*=B;h^=h>>29;h*=C;return h^h>>32;}
static int scan(const char*rel){char d[2048];snprintf(d,2048,"%s/%s",base,rel);DIR*o=opendir(d);if(!o)return 0;struct dirent*e;while((e=readdir(o))){if(e->d_name[0]=='.')continue;char r[1024];snprintf(r,1024,"%s%s%s",rel,*rel?"/":"",e->d_name);char p[2048];snprintf(p,2048,"%s/%s",base,r);struct stat s;if(lstat(p,&s))return 0;if(S_ISDIR(s.st_mode)){if(!scan(r))return 0;}else if(S_ISREG(s.st_mode)&&strlen(r)<512){if(nf==cf)F=realloc(F,(cf=cf*2+1024)*sizeof*F);Fl*f=F+nf++;memset(f,0,sizeof*f);strcpy(f->name,r);f->n=s.st_size;f->b=malloc(f->n+8);FILE*i=fopen(p,"rb");if(!i||fread(f->b,1,f->n,i)!=f->n)return 0;fclose(i);}else return 0;}closedir(o);return 1;}
static int ends(const char*a,const char*b){size_t x=strlen(a),y=strlen(b);return x>=y&&!strcmp(a+x-y,b);}
static int coded(Fl*f){if(f->n<8)return 0;static const char*m[]={"UTXI","UTM1","UTH1","UTS1","OggS","\xff\xd8\xff","UTA1","UTP1","UTK1"};for(int i=0;i<9;i++)if(!memcmp(f->b,m[i],i==5?3:4))return 1;if(!memcmp(f->b+4,"ftyp",4)||!memcmp(f->b+1,"PNG",3)||!memcmp(f->b,"\xfd""7zXZ",5))return 1;return ends(f->name,"effects.z")||ends(f->name,".z");}
static int cmpf(const void*a,const void*b){const Fl*x=a,*y=b;if(x->cls!=y->cls)return x->cls-y->cls;const char*p=strrchr(x->name,'/'),*q=strrchr(y->name,'/');p=p?p:x->name;q=q?q:y->name;int c=strcmp(p,q);return c?c:strcmp(x->name,y->name);}
static int nx_;static void*probe(void*z){for(;;){int i=__sync_fetch_and_add(&nx_,1);if(i>=nf)return 0;Fl*f=F+i;if(!f->head)continue;size_t best=~0ul,s=MIN(f->head,65536);for(int m=0;m<3;m++){Rng t={s,m};Rc r={.range=~0u};lz(&r,f->b+(f->head-s)/2/4*4,s,&t);if(r.n<best)best=r.n,f->mode=m;free(r.b);}}}
// Long repeats between stored files, as (at, from, length) in the expanded form.
typedef struct{u32 at,from,n;}Rep;
static Rep*repeats(const u8*x,const u32(*sp)[2],int ns,int*out){int bits=22,n=0,cap=0;u32*h=calloc(1<<bits,4);Rep*r=0;
#define HX(p) ({u64 a_,b_;memcpy(&a_,p,8);memcpy(&b_,(p)+24,8);(u32)((a_*0x9E3779B185EBCA87ull^b_*0xC2B2AE3D27D4EB4Full)*0x165667B19E3779F9ull>>(64-bits));})
 for(int k=0;k<ns;k++){size_t i=sp[k][0],e=sp[k][1],lo=i,in=(i+15)&~(size_t)15;
  while(i+32<=e){u32 q=h[HX(x+i)];
   if(q&&!memcmp(x+q,x+i,32)){size_t a=i,b=q,m=32;while(a>lo&&b>0&&x[a-1]==x[b-1])a--,b--,m++;while(a+m<e&&x[a+m]==x[b+m])m++;
    if(b+m<=a&&m>=64){if(n==cap)r=realloc(r,(cap=cap*2+256)*sizeof*r);r[n++]=(Rep){(u32)a,(u32)b,(u32)m};i=lo=a+m;in=(i+15)&~(size_t)15;continue;}}
   if(i==in){if(i)h[HX(x+i)]=(u32)i;in+=16;}
   i++;}}
 free(h);*out=n;return r;}
int main(int c,char**v){if(c!=3)return 2;snprintf(base,1024,"%s/Games",v[1]);if(!scan("")||nf>65536)return 1;int bank=0;
 for(int i=0;i<nf;i++){Fl*f=F+i;f->head=f->n;if(!strcmp(f->name,"textures.bin")){bank=1;f->head=f->n>4&&!memcmp(f->b,"UTX1",4)?57126:0;f->cls=9;}else if(coded(f)){f->head=0;f->cls=8;}else f->cls=ends(f->name,".tsv")||ends(f->name,".txt")||ends(f->name,".sky")?0:ends(f->name,"rig.bin")?1:ends(f->name,".bin")?2:3;}
 if(!bank)return 1;pthread_t t[8];for(int i=0;i<8;i++)pthread_create(t+i,0,probe,0);for(int i=0;i<8;i++)pthread_join(t[i],0);
 qsort(F,nf,sizeof*F,cmpf);
 // solid = [u16 name length, u32 size, u32 head, name]... then all heads. The expanded form has records in the same order.
 size_t ns=0,no=0,nx=0;for(int i=0;i<nf;i++){size_t l=strlen(F[i].name);ns+=10+l+F[i].head;no+=F[i].n-F[i].head;nx+=6+l+F[i].n;}
 u8*s=0,*x_=malloc(nx+8),*o=malloc(no+8);Rng*g=calloc(nf+2,sizeof*g);int ng=0;size_t p=0,q=0,w=0;int*al=malloc(4*nf);
 for(int i=0;i<nf;i++){Fl*f=F+i;al[i]=-1;if(!f->head&&f->n)for(int j=0;j<i;j++)if(F[j].n==f->n&&!F[j].head&&!memcmp(F[j].b,f->b,f->n)){al[i]=j;break;}}
 u32(*sp)[2]=malloc(8ul*nf);int nsp=0,nr=0;
 for(int i=0;i<nf;i++){Fl*f=F+i;u16 l=strlen(f->name);u32 z=f->n;if(al[i]>=0)z=0x80000000u|al[i];memcpy(x_+q,&l,2);memcpy(x_+q+2,&z,4);memcpy(x_+q+6,f->name,l);q+=6+l;if(al[i]<0){memcpy(x_+q,f->b,f->n);if(f->n>f->head){sp[nsp][0]=q+f->head;sp[nsp++][1]=q+f->n;}q+=f->n;}}
 Rep*rep=repeats(x_,sp,nsp,&nr);s=malloc(ns+nr*12ul+8);
 for(int i=0;i<nf;i++){Fl*f=F+i;u16 l=strlen(f->name);u32 z=f->n,h=al[i]>=0?0x80000000u|al[i]:f->head;memcpy(s+p,&l,2);memcpy(s+p+2,&z,4);memcpy(s+p+6,&h,4);memcpy(s+p+10,f->name,l);p+=10+l;}
 memcpy(s+p,rep,nr*12ul);p+=nr*12ul;size_t dir=p;g[ng].end=p;g[ng++].mode=0;
 for(int i=0;i<nf;i++){Fl*f=F+i;if(al[i]>=0){continue;}memcpy(s+p,f->b,f->head);p+=f->head;if(f->head){if(g[ng-1].mode==f->mode)g[ng-1].end=p;else{g[ng].end=p;g[ng++].mode=f->mode;}}}
 {int k=0;for(int i=0;i<nsp;i++){u32 a=sp[i][0],e=sp[i][1];while(a<e){u32 z=k<nr&&rep[k].at<e?rep[k].at:e;memcpy(o+w,x_+a,z-a);w+=z-a;a=z;if(k<nr&&rep[k].at==a)a+=rep[k++].n;}}}
 Rc r={.range=~0u};lzopt(&r,s,p,g,128);for(int i=0;i<5;i++)shiftlow(&r);
 u8*d=calloc(1,p+8);Rc y={.range=~0u,.dec=1,.b=r.b,.n=r.n};for(int i=0;i<4;i++)y.code=y.code<<8|y.b[y.at++];lz(&y,d,p,g);if(memcmp(d,s,p))return 3;
 FILE*f=fopen(v[2],"wb");if(!f)return 1;u32 h[6]={(u32)q,(u32)p,(u32)dir,(u32)r.n,(u32)ng,(u32)nf};u64 sum=xxh(x_,q);fwrite("UPA3",1,4,f);fwrite(h,4,6,f);fwrite(&sum,8,1,f);for(int i=0;i<ng;i++){u32 e=(u32)g[i].end;u8 m=g[i].mode;fwrite(&e,4,1,f);fwrite(&m,1,1,f);}fwrite(r.b,1,r.n,f);fwrite(o,1,w,f);long tot=ftell(f);if(fclose(f))return 1;
 fprintf(stderr,"%d files, %zu expanded, %zu shared history -> %zu, %zu passed through, %d repeats, %ld total\n",nf,q,p,r.n,w,nr,tot);return 0;}
